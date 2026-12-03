"""Revision-scoped planning suggestions and submission-scoped evidence votes."""
from contextlib import closing
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from board import Board, SCHEMA
from drafting import submission
from workers import WorkerError, Workers


class CommunityFeedbackTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)

    def test_public_draft_credit_comes_from_the_first_named_roadmap_editor(self):
        board = Board(self.directory / 'board.sqlite3')
        fields = ('Ticket', 'Physics', 'Count states', 'Check')
        manual = board.propose('private-writer-key', *fields, author_login='writer')
        board.edit_goal('private-writer-key', manual, *fields, revision=1, roadmap='Count.', editor_login='writer')
        board.edit_goal('private-writer-key', manual, *fields, revision=2, roadmap='Count again.', editor_login='later')
        prefills = board.propose('prefilled', *fields, roadmap='Built-in plan.', author_login='original')
        sample = board.propose('preview-author:example', *fields)
        board.edit_goal('preview-author:example', sample, *fields, revision=1, roadmap='Worked example.')
        anonymous = board.propose('private-guest-key', *fields)
        board.edit_goal('private-guest-key', anonymous, *fields, revision=1, roadmap='Anonymous plan.')
        legacy = board.propose('legacy-owner', *fields, author_login='legacy')
        with closing(board.connect()) as conn, conn:
            conn.execute('UPDATE goal_revisions SET sample_editor = ? WHERE revision = 2 AND goal_id IN (?, ?)',
                         ('example-editor', sample, anonymous))
            conn.execute('UPDATE goals SET revision = 4 WHERE id = ?', (legacy,))
            conn.execute('UPDATE goal_revisions SET revision = 4 WHERE goal_id = ?', (legacy,))
        for supporter in ('first-reader', 'second-reader'):
            board.vote(supporter, 'goal', legacy, 1)
        ticket = board.invite_draft(legacy, 4, volunteer_login='volunteer')['pairing_code']
        board.draft_agent(ticket, {'action': 'claim'}, build_brief=lambda goal, feedback: 'Brief')
        board.draft_agent(ticket, submission(), build_brief=None)

        credits = {row['id']: row['draft_contributors'] for row in board.get()['goals']}
        self.assertEqual(credits[manual], [{'author_login': 'writer', 'sample_author': None}])
        self.assertEqual(credits[sample], [{'author_login': None, 'sample_author': 'example-editor'}])
        self.assertEqual(credits[prefills], [])
        self.assertEqual(credits[anonymous], [])
        self.assertEqual(credits[legacy], [{'author_login': 'volunteer', 'sample_author': None}])

    def test_ranked_planning_feedback_survives_migration_and_stays_on_its_revision(self):
        path = self.directory / 'board.sqlite3'
        old_schema = SCHEMA.replace(
            ",\n    feedback_kind TEXT CHECK (feedback_kind IN ('roadmap', 'evidence'))", '',
        )
        with closing(sqlite3.connect(path)) as conn, conn:
            conn.executescript(old_schema)
            conn.execute("""
                INSERT INTO goals (id, title, category, description, evidence, author_voter)
                VALUES ('goal', 'Ticket', 'Physics', 'Count states', 'Check', 'author')
            """)
            conn.execute("""
                INSERT INTO directions (id, goal_id, text, kind)
                VALUES ('existing', 'goal', 'Clarify the prompt', 'prompt')
            """)
        board = Board(path)
        self.assertEqual(board.get()['goals'][0]['directions'][0]['kind'], 'prompt')

        suggestion = board.add_direction('one', 'goal', 'Use a transfer matrix.', question_revision=1, kind='roadmap')
        request = board.add_direction('two', 'goal', 'Show the multiplicities.', question_revision=1, kind='evidence')
        reply = board.add_direction('two', 'goal', 'Reply to the proposal.', question_revision=1,
                                    kind='roadmap', reply_to=suggestion)
        deleted = board.add_direction('two', 'goal', 'Withdrawn suggestion.', question_revision=1, kind='roadmap')
        board.delete_direction('two', deleted)
        board.vote('one', 'direction', request, 1)
        board.vote('one', 'direction', reply, 1)
        board.edit_goal('author', 'goal', 'Ticket', 'Physics', 'Count domain walls', 'Check', revision=1)
        second = board.add_direction('two', 'goal', 'Show the wall count.', question_revision=2, kind='evidence')

        reopened = Board(path)
        comments = {row['id']: row for row in reopened.get()['goals'][0]['directions']}
        self.assertEqual((comments[request]['kind'], comments[request]['likes']), ('evidence', 1))
        # A revision's feedback is its own comments, most liked first, then everything said before it.
        self.assertEqual([row['id'] for row in reopened.roadmap_feedback('goal', 1)], [request, suggestion, 'existing'])
        self.assertEqual([row['id'] for row in reopened.roadmap_feedback('goal', 2)],
                         [second, request, 'existing', suggestion])
        with self.assertRaises(ValueError):
            board.add_direction('one', 'goal', 'A revision is required.', kind='evidence')

    def test_submission_votes_are_public_counts_and_preserved_for_the_next_attempt(self):
        path = self.directory / 'workers.sqlite3'
        workers = Workers(path)
        scope = {'goal_id': 'goal', 'revision': 1}

        def pair():
            invite = workers.invite(**scope, brief='Count states.', claimant_id='claimant')
            return workers.report(invite['pairing_code'], {'name': 'Local agent', 'status': 'working'})

        first = pair()
        worker_id = first['worker']['id']
        vote = {**scope, 'worker_id': worker_id, 'value': -1}
        with self.assertRaises(WorkerError):
            workers.vote_evidence(vote, voter_id='alice')
        workers.report(first['token'], {'status': 'evidence-ready', 'summary': 'State count.'})
        with self.assertRaises(WorkerError):
            workers.vote_evidence({**vote, 'revision': 2}, voter_id='alice')
        with self.assertRaises(WorkerError):
            workers.vote_evidence({**vote, 'goal_id': 'other'}, voter_id='alice')
        with self.assertRaises(WorkerError):
            workers.vote_evidence({**vote, 'value': True}, voter_id='alice')

        workers.vote_evidence(vote, voter_id='alice')
        workers.vote_evidence(vote, voter_id='alice')
        workers.vote_evidence({**vote, 'value': 1}, voter_id='bob')
        workers.vote_evidence({**vote, 'value': 1}, voter_id='alice')
        workers.vote_evidence({**vote, 'value': 0}, voter_id='bob')
        workers.vote_evidence(vote, voter_id='bob')
        workers = Workers(path)
        signed_out, = workers.get()['workers']
        self.assertEqual(signed_out['evidence_feedback'], {'meets': 1, 'needs_more': 1, 'vote': 0})
        self.assertEqual(workers.get(voter_id='bob')['workers'][0]['evidence_feedback']['vote'], -1)
        self.assertEqual(signed_out['reviews'], [])

        workers.review({**scope, 'worker_id': worker_id, 'decision': 'request-changes',
                        'reason': 'Report the multiplicities.', 'previous_review_id': None},
                       reviewer_id='reviewer', reviewer_login='reviewer')
        followup = pair()
        self.assertEqual(followup['previous_submission']['evidence_feedback'], {'meets': 1, 'needs_more': 1})
        self.assertNotIn('evidence_feedback', followup['worker'])

    def test_sample_submissions_cannot_collect_votes(self):
        workers = Workers(self.directory / 'workers.sqlite3')
        with closing(workers._connect()) as conn, conn:
            conn.execute("""
                INSERT INTO oracle_workers
                    (id, token_hash, goal_id, name, status, summary, revision, updated_at)
                VALUES ('demo', 'arena-example:demo', 'goal', 'Demo', 'evidence-ready', 'Example result', 1, 0)
            """)
        self.assertNotIn('evidence_feedback', workers.get()['workers'][0])
        with self.assertRaises(WorkerError):
            workers.vote_evidence({'goal_id': 'goal', 'revision': 1, 'worker_id': 'demo', 'value': 1}, voter_id='one')
