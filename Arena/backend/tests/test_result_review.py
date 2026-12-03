"""Native result decisions against the real HTTP API using local fixture identities."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing
from pathlib import Path
import sqlite3
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_goal_approval as fixture


class ResultReviewTests(unittest.TestCase):
    def setUp(self):
        self.host = fixture.GoalApprovalTests()
        self.host.setUp()
        self.addCleanup(self.host.doCleanups)
        self.author, self.claimant, self.reviewer, self.participant = (
            self.host.session(user) for user in (fixture.AUTHOR, fixture.MAINTAINER, fixture.REVIEWER, fixture.PARTICIPANT))
        self.service = ExitStack()
        self.addCleanup(self.service.close)
        self.start()
        self.goal = self.post('/api/goals', fixture.FIELDS, self.author)['created']
        self.post('/api/goals/queue', {'id': self.goal, 'revision': 1, 'queued': True}, self.claimant)
        self.scope = {'goal_id': self.goal, 'revision': 1}

    def start(self):
        self.request = self.service.enter_context(self.host.serve())

    def post(self, path, payload, cookie=None, *, token=None, status=200):
        code, data = self.request(path, payload, cookie=cookie, token=token)
        self.assertEqual(code, status, data)
        return data

    def pair(self):
        invite = self.post('/api/workers/invite', self.scope, self.claimant, status=201)
        return self.post('/api/workers/report', {'name': 'Finite counter', 'status': 'working'},
                         token=invite['pairing_code'])

    def submit(self, result='Counted 140 states with four domain walls.'):
        agent = self.pair()
        self.post('/api/workers/report', {'status': 'evidence-ready', 'summary': result}, token=agent['token'])
        return agent

    def decision(self, agent, decision='accept', reason='Independently checked the count.', previous=None):
        return {**self.scope, 'worker_id': agent['worker']['id'], 'decision': decision,
                'reason': reason, 'previous_review_id': previous}

    def workers(self, cookie=None):
        status, data = self.request('/api/workers', cookie=cookie)
        self.assertEqual(status, 200)
        return {worker['id']: worker for worker in data['workers']}

    def test_changes_fresh_attempt_accept_restart_and_reopen(self):
        first = self.submit()
        worker_id = first['worker']['id']
        self.assertTrue(self.workers(self.reviewer)[worker_id]['can_review'])
        self.assertFalse(self.workers(self.claimant)[worker_id]['can_review'])
        changes = self.decision(first, 'request-changes', 'Include the boundary bond and the full multiplicity table.')
        self.post('/api/workers/review', changes, self.reviewer)
        self.post('/api/workers/review', changes, self.reviewer)
        self.assertEqual(len(self.workers()[worker_id]['reviews']), 1)
        second = self.pair()
        self.assertEqual(second['brief'], first['brief'])
        self.assertEqual(second['previous_submission']['reason'], changes['reason'])
        self.assertEqual(second['previous_submission']['worker_id'], worker_id)
        final = 'Enumeration and transfer matrix agree: [2,0,56,0,140,0,56,0,2].'
        self.post('/api/workers/report', {'status': 'evidence-ready', 'summary': final}, token=second['token'])
        accept = self.decision(second)
        self.post('/api/workers/review', accept, self.reviewer)
        self.post('/api/workers/review', accept, self.reviewer)
        self.post('/api/workers/invite', self.scope, self.claimant, status=409)
        self.post('/api/goals/queue', {'id': self.goal, 'revision': 1, 'queued': False}, self.author, status=409)
        self.post('/api/workers/report', {'summary': 'Replaced evidence'}, token=second['token'], status=409)
        self.service.close()
        self.start()
        submitted = self.workers()[second['worker']['id']]
        self.assertEqual(submitted['summary'], final)
        self.assertEqual(submitted['owner_github'], fixture.MAINTAINER[1])
        review, = submitted['reviews']
        self.assertEqual((review['decision'], review['reviewer_login']), ('accept', fixture.REVIEWER[1]))
        reopen = self.decision(second, 'reopen', 'Check the convention for the bond energy.', review['id'])
        self.post('/api/workers/review', {**reopen, 'previous_review_id': None}, self.reviewer, status=409)
        self.post('/api/workers/review', reopen, self.reviewer)
        self.post('/api/workers/review', reopen, self.reviewer)
        worker = self.workers()[second['worker']['id']]
        self.assertEqual([row['decision'] for row in worker['reviews']], ['accept', 'reopen'])
        self.assertEqual(worker['summary'], final)
        self.assertEqual(self.pair()['previous_submission']['reason'], reopen['reason'])

    def test_decision_requires_verified_independent_maintainer_and_exact_submission(self):
        agent = self.submit()
        decide = self.decision(agent)
        path = '/api/workers/review'
        self.post(path, decide, token=agent['token'], status=401)
        self.post(path, decide, self.participant, status=403)
        self.post(path, decide, self.claimant, status=403)
        for changes, status in [({'revision': 2}, 409), ({'worker_id': 'absent'}, 409),
                                ({'reason': ''}, 400), ({'decision': 'reopen'}, 409)]:
            self.post(path, {**decide, **changes}, self.reviewer, status=status)
        with closing(sqlite3.connect(self.host.workers_db)) as conn, conn:
            conn.execute('UPDATE oracle_workers SET claimant_id=NULL')
        self.post(path, decide, self.reviewer, status=403)
        self.assertFalse(self.workers(self.reviewer)[agent['worker']['id']]['can_review'])

    def test_participant_evidence_votes_are_advisory_and_follow_the_saved_submission(self):
        agent = self.submit()
        worker_id = agent['worker']['id']
        path = '/api/workers/evidence-vote'
        vote = {**self.scope, 'worker_id': worker_id, 'value': -1}
        self.post(path, vote, token=agent['token'], status=401)
        self.post(path, {**vote, 'revision': 2}, self.participant, status=409)
        self.post(path, vote, self.participant)
        self.assertEqual(self.workers(self.participant)[worker_id]['evidence_feedback']['vote'], -1)
        public = self.workers()[worker_id]
        self.assertEqual(public['evidence_feedback'], {'meets': 0, 'needs_more': 1, 'vote': 0})
        self.assertEqual(public['reviews'], [])
        self.post('/api/workers/invite', self.scope, self.claimant, status=409)

        self.post('/api/workers/review', self.decision(agent, 'request-changes', 'Show the state table.'), self.reviewer)
        self.assertEqual(self.pair()['previous_submission']['evidence_feedback'], {'meets': 0, 'needs_more': 1})

    def test_historical_evidence_remains_readable_after_new_revision(self):
        submitted = self.submit()
        change = self.decision(submitted, 'request-changes', 'Please state the boundary assumption.')
        self.post('/api/workers/review', change, self.reviewer)
        # Load a second revision through the internal fixture path.
        fixture.Board(self.host.database).edit_goal(
            f'github:{fixture.AUTHOR[0]}', self.goal, **{**fixture.FIELDS, 'description': 'State the boundary assumption.'},
            revision=1, hosted=True,
        )
        self.post('/api/goals/queue', {'id': self.goal, 'revision': 2, 'queued': True}, self.claimant)
        self.post('/api/workers/review', self.decision(submitted), self.reviewer, status=409)
        self.post('/api/workers/review', {**self.decision(submitted), 'revision': 2}, self.reviewer, status=409)
        historical = self.workers()[submitted['worker']['id']]
        self.assertEqual(historical['revision'], 1)
        self.assertEqual(historical['reviews'][0]['reason'], change['reason'])
        self.scope['revision'] = 2
        self.assertNotIn('previous_submission', self.pair())

    def test_competing_decisions_record_one_outcome_and_empty_evidence_cannot_pass(self):
        # A result with neither a summary nor an evidence link is refused at submission, for any kind of claim.
        retry = self.pair()
        self.post('/api/workers/report', {'status': 'evidence-ready', 'summary': ''}, token=retry['token'], status=400)
        self.post('/api/workers/report', {'status': 'evidence-ready', 'summary': 'Counted 140 states.'}, token=retry['token'])
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(lambda d: self.request('/api/workers/review', d, cookie=self.reviewer),
                                      (self.decision(retry), self.decision(retry, 'request-changes', 'Show the table.'))))
        self.assertEqual(sorted(code for code, _ in responses), [200, 409])
        self.assertEqual(len(self.workers()[retry['worker']['id']]['reviews']), 1)
