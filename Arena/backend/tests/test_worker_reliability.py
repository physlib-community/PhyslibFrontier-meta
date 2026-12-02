"""Exercise native claim recovery and terminal report retries over loopback HTTP."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing
from pathlib import Path
import secrets
import sqlite3
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_goal_approval as fixture


class WorkerReliabilityTests(unittest.TestCase):
    def setUp(self):
        self.host = fixture.GoalApprovalTests()
        self.host.setUp()
        self.addCleanup(self.host.doCleanups)
        self.author = self.host.session(fixture.AUTHOR)
        self.claimant = self.host.session(fixture.PARTICIPANT)
        self.reviewer = self.host.session(fixture.MAINTAINER)
        self.service = ExitStack()
        self.addCleanup(self.service.close)
        self.restart()
        self.goal = self.post('/api/goals', fixture.FIELDS, self.author)['created']
        self.post('/api/goals/queue', {'id': self.goal, 'revision': 1, 'queued': True}, self.reviewer)
        self.scope = {'goal_id': self.goal, 'revision': 1}
        self.claim = {'name': 'Proof checker', 'status': 'working',
                      'retry_key': 'oracle_retry_' + secrets.token_urlsafe(32)}

    def restart(self, **kwargs):
        self.service.close()
        self.request = self.service.enter_context(self.host.serve(**kwargs))

    def post(self, path, payload, cookie=None, *, token=None, status=200):
        code, data = self.request(path, payload, cookie=cookie, token=token)
        self.assertEqual(code, status)
        self.assertIsInstance(data, dict)
        if code >= 400:
            self.assertNotIn('token', data)
        return data

    def invite(self, **changes):
        return self.post('/api/workers/invite', {**self.scope, **changes}, self.claimant, status=201)

    def report(self, token, payload, status=200):
        return self.post('/api/workers/report', payload, token=token, status=status)

    def snapshot(self):
        with closing(sqlite3.connect(self.host.workers_db)) as conn:
            return tuple(conn.execute(f'SELECT * FROM {table} ORDER BY rowid').fetchall()
                         for table in ('oracle_workers', 'worker_updates', 'worker_reviews'))

    def test_claim_recovery_keeps_original_assignment_and_checks_both_secrets(self):
        invite = self.invite()
        other_invite = self.invite()
        token = invite['pairing_code']
        self.report(token, {**self.claim, 'retry_key': None}, 400)
        first = self.report(token, self.claim)
        self.assertEqual(first['brief'], invite['brief'])
        self.assertEqual(first['worker']['owner_github'], fixture.PARTICIPANT[1])
        snapshot = self.snapshot()
        self.restart()
        self.report(token, {'name': self.claim['name'], 'status': 'working'}, 401)
        self.report(token, {**self.claim, 'retry_key': 'oracle_retry_' + secrets.token_urlsafe(32)}, 401)
        self.report(token, {**self.claim, 'owner': 'Someone else'}, 409)
        self.report(token, {**self.claim, 'name': 'Different agent'}, 409)
        self.report(other_invite['pairing_code'], self.claim, 409)
        recovered = self.report(token, {**self.claim, 'name': '  Proof checker  '})
        self.assertTrue(recovered['token'] == first['token'])
        self.assertEqual({key: value for key, value in recovered.items() if key != 'token'},
                         {key: value for key, value in first.items() if key != 'token'})
        self.assertTrue(self.snapshot() == snapshot)
        view_status, view = self.request('/api/workers')
        self.assertEqual(view_status, 200)
        self.assertEqual(len(view['workers']), 1)
        self.assertEqual(len(view['events']), 1)
        for secret in (token, self.claim['retry_key'], first['token']):
            self.assertFalse(secret in str(view))
            self.assertFalse(secret.encode() in self.host.workers_db.read_bytes())
        self.report(recovered['token'], {'summary': self.claim['retry_key']}, 400)
        self.report(recovered['token'], {'retry_key': self.claim['retry_key']}, 400)
        update = self.report(recovered['token'], {'summary': 'Checked the first identity.'})
        self.assertEqual(update['worker']['summary'], 'Checked the first identity.')

    def test_concurrent_redemption_creates_one_worker(self):
        token = self.invite()['pairing_code']
        with ThreadPoolExecutor(max_workers=2) as pool:
            first, second = pool.map(lambda _: self.report(token, self.claim), range(2))
        self.assertTrue(first['token'] == second['token'])
        self.assertEqual(first['worker']['id'], second['worker']['id'])
        workers, updates, _ = self.snapshot()
        self.assertEqual((len(workers), len(updates)), (1, 1))

    def test_recovery_honors_active_lease_and_withdrawn_revision(self):
        token = self.invite()['pairing_code']
        unclaimed = self.invite()['pairing_code']
        self.report(token, self.claim)
        with closing(sqlite3.connect(self.host.workers_db)) as conn, conn:
            conn.execute('UPDATE oracle_workers SET updated_at = 0')
        self.report(token, self.claim, 410)
        self.post('/api/goals/queue', {'id': self.goal, 'revision': 1, 'queued': False}, self.reviewer)
        self.report(token, self.claim, 409)
        self.report(unclaimed, self.claim, 409)

    def test_recovery_honors_invite_expiry_and_preview_write_denial(self):
        token = self.invite()['pairing_code']
        self.report(token, self.claim)
        self.restart(read_only=True)
        self.report(token, self.claim, 403)
        self.restart()
        with closing(sqlite3.connect(self.host.workers_db)) as conn, conn:
            conn.execute('UPDATE worker_claim_retries SET expires_at = 0')
        self.report(token, self.claim, 401)

    def test_terminal_replay_leaves_evidence_reviews_and_new_attempt_untouched(self):
        # Legacy redemption stays one-shot, including if a retry key is added later.
        invite = self.invite()['pairing_code']
        pair = self.report(invite, {'name': self.claim['name']})
        self.report(invite, {'name': self.claim['name']}, 401)
        self.report(invite, self.claim, 401)
        token = pair['token']
        evidence = {'status': 'evidence-ready', 'summary': 'Checked the identities.',
                    'evidence_url': 'https://github.com/physlib/artifact'}
        original = self.report(token, evidence)
        self.post('/api/workers/review', {**self.scope, 'worker_id': original['worker']['id'],
                  'decision': 'request-changes', 'reason': 'Add the third identity.',
                  'previous_review_id': None}, self.reviewer)
        retry_invite = self.invite()['pairing_code']
        self.report(retry_invite, {'name': 'Independent attempt'})
        self.restart()
        snapshot = self.snapshot()
        replay = self.report(token, {**evidence, 'summary': '  Checked the identities.  '})
        self.assertEqual(replay, original)
        for changes in ({'name': 'Renamed'}, {'summary': 'New evidence'}, {'evidence_url': None}, {'status': 'working'}):
            self.report(token, {**evidence, **changes}, 409)
        self.report(token, {**evidence, 'owner': 'Different owner'}, 400)
        self.assertTrue(self.snapshot() == snapshot)

    def test_done_can_be_replayed_after_restart_without_renewing_the_assignment(self):
        invite = self.invite()['pairing_code']
        pair = self.report(invite, {'name': self.claim['name']})
        token = pair['token']
        done = {'status': 'done', 'summary': 'Stopped before producing evidence.'}
        with ThreadPoolExecutor(max_workers=2) as pool:
            original, duplicate = pool.map(lambda _: self.report(token, done), range(2))
        self.assertEqual(duplicate, original)
        self.assertEqual(len(self.snapshot()[1]), 2)
        self.restart()
        snapshot = self.snapshot()
        self.assertEqual(self.report(token, done), original)
        self.report(token, {**done, 'status': 'evidence-ready'}, 409)
        self.assertTrue(self.snapshot() == snapshot)
