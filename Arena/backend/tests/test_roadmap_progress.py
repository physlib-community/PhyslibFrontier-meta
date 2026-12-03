"""Exercise explicit roadmap progress over the real worker HTTP routes."""
from contextlib import closing
from hashlib import sha256
from pathlib import Path
import secrets
import sqlite3
import sys
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_goal_approval as fixture
from roadmap_progress import roadmap_acceptance_criteria, roadmap_step_total


class RoadmapProgressTests(unittest.TestCase):
    def setUp(self):
        self.host = fixture.GoalApprovalTests()
        self.host.setUp()
        self.addCleanup(self.host.doCleanups)
        self.author = self.host.session(fixture.AUTHOR)
        self.claimant = self.host.session(fixture.PARTICIPANT)
        self.reviewer = self.host.session(fixture.MAINTAINER)

    def call(self, request, path, payload=None, *, cookie=None, token=None, expected=200):
        code, response = request(path, payload, cookie=cookie, token=token)
        self.assertEqual(code, expected, response)
        return response

    def approve(self, request, goal, revision):
        self.call(request, '/api/goals/queue', {'id': goal, 'revision': revision, 'queued': True},
                  cookie=self.reviewer)

    def invite(self, request, goal, revision):
        return self.call(request, '/api/workers/invite', {'goal_id': goal, 'revision': revision},
                         cookie=self.claimant, expected=201)['pairing_code']

    def report(self, request, token, payload, expected=200):
        return self.call(request, '/api/workers/report', payload, token=token, expected=expected)

    def assert_progress(self, row, completed, total, revision=1):
        self.assertEqual((row['completed_steps'], row['total_steps'], row['revision']),
                         (completed, total, revision))

    def test_step_count_matches_reader_list_precedence(self):
        self.assertIsNone(roadmap_step_total('## Layer 1\nAn outline\n- Plain bullet\n```\n1. Code\n```'))
        self.assertEqual(roadmap_step_total('1. Derive\r\n   1. Details\r\n2) Verify\r\n'), 2)
        self.assertEqual(roadmap_step_total('1. Outline\n    - [ ] Derive\n- [X] Verify\n~~~\n- [ ] Code\n~~~~\n'), 2)

    def test_acceptance_criteria_are_the_single_top_level_section(self):
        roadmap = ('# Approach\nCheck the canonical normalization.\n\n'
                   '```markdown\n# Acceptance criteria\nAn example heading\n```\n\n'
                   '# Steps\n1. Compare both limits.\n\n'
                   '# Acceptance criteria\nShow the limits agree.\n- State the assumptions.\n\n# References\nA paper.')
        self.assertEqual(roadmap_acceptance_criteria(roadmap), 'Show the limits agree.\n- State the assumptions.')
        self.assertEqual(roadmap_acceptance_criteria('# Steps\n1. Compare both limits.'), '')
        self.assertEqual(roadmap_acceptance_criteria(
            '# Acceptance criteria\nOne claim.\n# Acceptance criteria\nAnother claim.'), '')

    def test_reports_preserve_heartbeat_recovery_and_review_semantics(self):
        fields = {**fixture.FIELDS, 'roadmap': '1. Derive\n2) Verify\n3. Record\n```lean\n4. Code\n```'}
        initial = {'name': 'Proof worker', 'retry_key': 'oracle_retry_' + secrets.token_urlsafe(32)}
        with self.host.serve() as request:
            goal = self.call(request, '/api/goals', fields, cookie=self.author)['created']
            self.approve(request, goal, 1)
            pair = self.invite(request, goal, 1)
            self.report(request, pair, {**initial, 'completed_steps': 0}, expected=400)
            claim = self.report(request, pair, initial)
            self.assert_progress(claim['worker'], None, 3)
            token = claim['token']
            for invalid in (True, -1, 1.0, '1', None, 4):
                with self.subTest(invalid=invalid):
                    self.report(request, token, {'completed_steps': invalid}, expected=400)
            self.report(request, token, {'total_steps': 4}, expected=400)
            worker = self.report(request, token, {'completed_steps': 0, 'status': 'working'})['worker']
            self.assert_progress(worker, 0, 3)
            self.assert_progress(self.report(request, token, {'completed_steps': 1})['worker'], 1, 3)
            self.assertEqual(self.report(request, pair, initial), claim)

        with closing(sqlite3.connect(self.host.workers_db)) as conn, conn:
            conn.execute('UPDATE oracle_workers SET updated_at = ? WHERE id = ?', (time.time() - 30, worker['id']))
        with self.host.serve() as request:
            before = self.call(request, '/api/workers')
            heartbeat = self.report(request, token, {})['worker']
            self.assertGreater(heartbeat['updated_at'], before['workers'][0]['updated_at'])
            self.assert_progress(heartbeat, 1, 3)
            self.assertEqual(self.call(request, '/api/workers')['events'], before['events'])

            evidence = {'status': 'evidence-ready', 'summary': 'The derivation is attached.',
                        'evidence_url': 'https://github.com/physlib-community/PhyslibFrontier-meta'}
            submission = self.report(request, token, evidence)
            self.assert_progress(submission['worker'], 1, 3)
            self.call(request, '/api/workers/review', {
                'goal_id': goal, 'revision': 1, 'worker_id': worker['id'], 'decision': 'accept',
                'reason': 'Accept the submitted derivation.', 'previous_review_id': None,
            }, cookie=self.reviewer)
            view = self.call(request, '/api/workers')
            self.assertEqual(view['workers'][0]['reviews'][0]['decision'], 'accept')
            self.assert_progress(view['workers'][0], 1, 3)
            self.assertEqual([(row['completed_steps'], row['total_steps']) for row in view['events']],
                             [(1, 3), (1, 3), (0, 3), (None, 3)])
            self.assertEqual(self.report(request, token, {**evidence, 'completed_steps': 1}), submission)
            self.report(request, token, {**evidence, 'completed_steps': 2}, expected=409)
            after = self.call(request, '/api/workers')
            self.assertEqual(after['workers'], view['workers'])
            self.assertEqual(after['events'], view['events'])

            timeline = self.call(request, '/api/timeline')['events']
            step_events = [row for row in timeline if row['kind'] in ('report', 'submission')]
            self.assertEqual([(row['kind'], row['completed_steps'], row['total_steps']) for row in step_events],
                             [('submission', 1, 3), ('report', 1, 3), ('report', 0, 3)])
            self.assertIsNone(next(row for row in timeline if row['kind'] == 'verdict').get('completed_steps'))

    def test_new_approval_keeps_the_old_attempts_total(self):
        fields = {**fixture.FIELDS, 'roadmap': '1. Derive\n2. Verify\n3. Record'}
        with self.host.serve() as request:
            goal = self.call(request, '/api/goals', fields, cookie=self.author)['created']
            self.approve(request, goal, 1)
            pair = self.invite(request, goal, 1)
            stale_pair = self.invite(request, goal, 1)
            first = self.report(request, pair, {'name': 'First worker'})
            terminal = {'status': 'done', 'completed_steps': 2}
            original = self.report(request, first['token'], terminal)
            self.assert_progress(original['worker'], 2, 3)

            # Load a second revision through the internal fixture path.
            fixture.Board(self.host.database).edit_goal(
                f'github:{fixture.AUTHOR[0]}', goal, **{**fields, 'roadmap': '- [x] Recheck\n- [ ] Record'},
                revision=1, hosted=True,
            )
            self.approve(request, goal, 2)
            self.report(request, stale_pair, {'name': 'Stale worker'}, expected=409)
            second = self.report(request, self.invite(request, goal, 2), {'name': 'Second worker'})
            self.assert_progress(second['worker'], None, 2, revision=2)
            self.report(request, second['token'], {'completed_steps': 3}, expected=400)
            self.assert_progress(self.report(request, second['token'], {'completed_steps': 2})['worker'],
                                 2, 2, revision=2)
            self.assertEqual(self.report(request, first['token'], terminal), original)
            events = self.call(request, '/api/workers')['events']
            self.assertEqual({(row['revision'], row['total_steps']) for row in events}, {(1, 3), (2, 2)})

    def test_no_explicit_steps_leaves_legacy_reports_unchanged(self):
        with self.host.serve() as request:
            goal = self.call(request, '/api/goals', fixture.FIELDS, cookie=self.author)['created']
            self.approve(request, goal, 1)
            claim = self.report(request, self.invite(request, goal, 1), {'name': 'Legacy worker'})
            self.assert_progress(claim['worker'], None, None)
            self.report(request, claim['token'], {'completed_steps': 0}, expected=400)
            update = self.report(request, claim['token'], {'status': 'done', 'summary': 'Stopped.'})
            self.assert_progress(update['worker'], None, None)

    def test_existing_database_migrates_with_unknown_counts(self):
        goal = fixture.Board(self.host.database).propose('legacy-author', **fixture.FIELDS, queued=True)
        token = 'oracle_worker_' + secrets.token_urlsafe(24)
        digest = sha256(token.encode('ascii')).hexdigest()
        now = time.time()
        with closing(sqlite3.connect(self.host.workers_db)) as conn, conn:
            conn.executescript('''
                CREATE TABLE oracle_workers (
                    id TEXT PRIMARY KEY, token_hash TEXT UNIQUE NOT NULL, goal_id TEXT NOT NULL,
                    name TEXT NOT NULL, status TEXT NOT NULL, summary TEXT NOT NULL, evidence_url TEXT,
                    updated_at REAL NOT NULL, revision INTEGER
                );
                CREATE TABLE worker_updates (
                    worker_id TEXT NOT NULL REFERENCES oracle_workers(id), name TEXT NOT NULL,
                    status TEXT NOT NULL, summary TEXT NOT NULL, evidence_url TEXT, recorded_at REAL NOT NULL
                );
            ''')
            conn.execute('''
                INSERT INTO oracle_workers (id, token_hash, goal_id, name, status, summary, updated_at, revision)
                VALUES ('old-worker', ?, ?, 'Pre-progress worker', 'working', '', ?, 1)
            ''', (digest, goal, now))
            conn.execute('''
                INSERT INTO worker_updates (worker_id, name, status, summary, recorded_at)
                VALUES ('old-worker', 'Pre-progress worker', 'working', '', ?)
            ''', (now,))
        with self.host.serve() as request:
            view = self.call(request, '/api/workers')
            self.assert_progress(view['workers'][0], None, None)
            self.assert_progress(view['events'][0], None, None)
            update = self.report(request, token, {'summary': 'Still compatible.'})
            self.assert_progress(update['worker'], None, None)
