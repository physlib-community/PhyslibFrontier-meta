"""Loopback Arena export tests with an in-memory GitHub Contents boundary."""

from argparse import Namespace
from base64 import b64decode, b64encode
from contextlib import closing
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch

import arena_repository as adapter

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from board import Board
from server import make_handler
from workers import Workers


class RepositoryTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.scratch = Path(directory.name)
        self.board = Board(self.scratch / 'board.sqlite3')
        self.workers = Workers(self.scratch / 'workers.sqlite3')
        self.ticket = self.board.propose('github:101', 'A first title', 'Physics', 'Original scope.', 'Check the limit.',
                                        author_login='stored-author', hosted=True)
        self.board.edit_goal('github:101', self.ticket, 'A revised title', 'Physics', 'Exact revised scope.',
                             'Check the finite case.', revision=1, editor_login='stored-author', hosted=True,
                             roadmap='1. Check the finite case.')
        self.board.set_goal_queued('github:102', self.ticket, True, revision=2, editor_login='stored-maintainer',
                                   hosted=True, maintainer_id='102')
        self.comment = self.board.add_direction('github:103', self.ticket, 'Keep the boundary term.',
                                                author_login='stored-commenter', question_revision=1)
        self.board.add_direction('github:104', self.ticket, 'Fixture discussion with no exportable identity.',
                                 author_login='arena-fixture-commenter', question_revision=2, reply_to=self.comment)
        deleted = self.board.add_direction('github:103', self.ticket, 'Removed context.', question_revision=2)
        self.board.delete_direction('github:103', deleted)
        self.handler = make_handler(self.board, workers=self.workers)

        class QuietHandler(self.handler):
            def log_message(self, *_):
                pass

        server = ThreadingHTTPServer(('127.0.0.1', 0), QuietHandler)
        self.addCleanup(server.server_close)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        self.base = f'http://127.0.0.1:{server.server_port}'
        self.args = Namespace(arena_url=self.base, ticket=self.ticket, revision=2,
                              ticket_repo='example/tickets', ticket_branch='pilot/tickets', writer_repo='example/physics',
                              include_comments=True, worker_id=None, writer_pr=None, check_receipt=None)

    def test_export_preserves_the_requested_revision_discussion_and_recorded_credit(self):
        body = adapter.document(self.args)
        self.assertEqual(adapter.document(self.args), body)
        for expected in ('Original scope.', 'Exact revised scope.', 'stored-author', 'stored-commenter',
                         'stored-maintainer', 'Keep the boundary term.', f'Reply to: `{self.comment}`',
                         'provider sign-in was not verified'):
            self.assertIn(expected, body)
        for excluded in ('github:101', 'github:103', 'arena-fixture-commenter', 'Removed context.', 'can_delete'):
            self.assertNotIn(excluded, body)
        self.args.revision = 1
        old = adapter.document(self.args)
        self.assertNotIn('Exact revised scope.', old)
        self.assertIn('Keep the boundary term.', old)
        self.args.revision = 17
        with self.assertRaisesRegex(adapter.ExportError, 'exact persisted ticket revision'):
            adapter.document(self.args)

    def test_cli_dry_run_prints_a_reviewable_record_without_github_access(self):
        result = subprocess.run([
            sys.executable, '-B', adapter.__file__, '--arena-url', self.base, '--ticket', self.ticket,
            '--revision', '2', '--ticket-repo', 'example/tickets', '--ticket-branch', 'pilot/tickets',
            '--writer-repo', 'example/physics', '--include-comments', '--dry-run',
        ], check=True, capture_output=True, text=True)
        plan = json.loads(result.stdout)
        self.assertEqual(plan['status'], 'dry-run')
        self.assertEqual(plan['path'], f'arena-tickets/{self.ticket}/revision-2.md')
        self.assertEqual(plan['body'], adapter.document(self.args))

    def test_checkpoint_work_and_its_verdict_are_credited_in_the_ticket_record(self):
        invite = self.workers.invite(self.ticket, owner_github='stored-writer', claimant_id='111',
                                     revision=2, brief='Exact revised scope.')
        claimed = self.workers.report(invite['pairing_code'], {'name': 'Writer agent'})
        self.assertNotIn('## Checkpoint work', adapter.document(self.args))  # a bare claim is not work
        self.workers.report(claimed['token'], {'status': 'evidence-ready', 'summary': 'Checked the finite case.'})
        self.workers.review({'goal_id': self.ticket, 'revision': 2, 'worker_id': claimed['worker']['id'],
                             'decision': 'accept', 'previous_review_id': None, 'reason': 'Meets the criteria.'},
                            reviewer_id='222', reviewer_login='stored-reviewer')
        body = adapter.document(self.args)
        for expected in ('## Checkpoint work', 'stored-writer', 'Writer agent', 'Checked the finite case.',
                         '**accept**', 'stored-reviewer', 'Meets the criteria.'):
            self.assertIn(expected, body)
        self.assertLessEqual({'stored-writer', 'stored-reviewer', 'stored-author', 'stored-commenter'},
                             set(self.args.contributors))

    def test_attachment_links_the_pinned_writer_artifact_independent_check_and_arena_verdict(self):
        commit = 'a' * 40
        digest = 'b' * 64
        artifact = f'https://github.com/example/physics/blob/{commit}/Frontier/Proof.lean#sha256={digest}'
        invite = self.workers.invite(self.ticket, owner_github='stored-writer', claimant_id='111',
                                     revision=2, brief='Exact revised scope.')
        claimed = self.workers.report(invite['pairing_code'], {'name': 'Writer'})
        worker = claimed['worker']['id']
        self.workers.report(claimed['token'], {'status': 'evidence-ready', 'summary': 'Checked the finite case.',
                                              'evidence_url': artifact})
        self.workers.review({'goal_id': self.ticket, 'revision': 2, 'worker_id': worker, 'decision': 'accept',
                             'previous_review_id': None, 'reason': 'Independent finite-case check.'},
                            reviewer_id='222', reviewer_login='stored-reviewer')
        receipt = self.scratch / 'check.json'
        payload = {'schema': 'arena-evidence-check-v1', 'goal_id': self.ticket, 'revision': 2, 'worker_id': worker,
                   'evidence_url': artifact, 'integrity': {'status': 'matched', 'expected_sha256': digest,
                                                           'observed_sha256': digest},
                   'lean': {'status': 'passed', 'log_sha256': 'c' * 64, 'diagnostic': 'omitted private log'}}
        receipt.write_text(json.dumps(payload))
        self.args.worker_id, self.args.writer_pr, self.args.check_receipt = worker, 7, receipt
        github = [{'head': {'sha': 'd' * 40}, 'user': {'login': 'github-writer'}}, [[{'sha': commit}]]]
        with patch.object(adapter, 'github', side_effect=github) as api:
            body = adapter.document(self.args)
        self.assertEqual(api.call_args_list[0].args, ('repos/example/physics/pulls/7',))
        self.assertEqual(api.call_args_list[1].kwargs, {'paginate': True})
        for expected in (artifact, 'github.com/example/physics/pull/7', 'stored-writer', 'github-writer',
                         'Independent Lean check: **passed**', 'stored-reviewer', '**accept**'):
            self.assertIn(expected, body)
        self.assertNotIn('omitted private log', body)
        self.assertFalse(claimed['token'] in body)
        self.assertFalse(invite['pairing_code'] in body)
        payload['worker_id'] = 'e' * 24
        receipt.write_text(json.dumps(payload))
        with patch.object(adapter, 'github', side_effect=github):
            with self.assertRaisesRegex(adapter.ExportError, 'does not match the submitted artifact'):
                adapter.document(self.args)
        raw_url = f'https://raw.githubusercontent.com/example/physics/{commit}/Frontier/Proof.lean#sha256={digest}'
        self.assertEqual(adapter.artifact_identity(raw_url, 'example/physics'), (commit, digest))
        with self.assertRaisesRegex(adapter.ExportError, 'commit-pinned'):
            adapter.artifact_identity(raw_url.replace(commit, 'main'), 'example/physics')

    def test_secret_in_selected_prose_fails_without_echo(self):
        value = 'Authorization: Bearer ' + 'oracle_worker_' + 'A' * 32
        self.board.add_direction('github:103', self.ticket, value, author_login='stored-commenter')
        with self.assertRaisesRegex(adapter.ExportError, 'private credential') as raised:
            adapter.document(self.args)
        self.assertFalse(value in str(raised.exception))
        self.args.include_comments = False
        self.assertNotIn('Public ticket discussion', adapter.document(self.args))

    def test_publish_is_deterministic_after_lost_response_and_preserves_other_writes(self):
        path = f'arena-tickets/{self.ticket}/revision-2.md'
        self.args.include_comments = False
        body = adapter.document(self.args)
        files = {}
        writes = []

        def github(endpoint, *, method='GET', body=None, missing=False):
            if '/branches/' in endpoint:
                self.assertTrue(endpoint.endswith('pilot%2Ftickets'))
                return {'name': 'pilot/tickets'}
            if endpoint.startswith('users/'):
                return {'id': 4242, 'login': endpoint[6:], 'type': 'User'}
            if method == 'GET':
                self.assertTrue(missing)
                return files.get(endpoint.split('?')[0])
            self.assertEqual(method, 'PUT')
            self.assertEqual(body.get('sha'), files.get(endpoint, {}).get('sha'))
            self.assertEqual(endpoint, 'repos/example/tickets/contents/' + path)
            # Each verified contributor is a co-author of the commit, so GitHub credits the record to them.
            credited = sorted({login for login in self.args.contributors if adapter.exportable(login)}, key=str.casefold)
            self.assertTrue(credited)
            self.assertEqual(body['message'].split('\n\n', 1)[1].splitlines(), [
                f'Co-authored-by: {login} <4242+{login}@users.noreply.github.com>' for login in credited])
            self.assertEqual(body['branch'], 'pilot/tickets')
            self.assertIn(self.ticket, b64decode(body['content']).decode())
            content = {'encoding': 'base64', 'type': 'file', 'content': body['content'], 'sha': f'blob-{len(writes)}',
                       'html_url': 'https://github.com/example/tickets/blob/pilot/tickets/' + path}
            writes.append(body)
            files[endpoint] = content
            if len(writes) == 1:
                raise adapter.ExportError('Lost response')
            return {'content': content, 'commit': {'sha': 'published-update'}}

        with patch.object(adapter, 'github', side_effect=github):
            with self.assertRaisesRegex(adapter.ExportError, 'Lost response'):
                adapter.publish(self.args, path, body)
            self.assertEqual(adapter.publish(self.args, path, body)['status'], 'unchanged')
            self.assertEqual(len(writes), 1)
            self.args.include_comments = True
            enriched = adapter.document(self.args)
            self.assertEqual(adapter.publish(self.args, path, enriched)['commit_sha'], 'published-update')
            self.assertEqual(len(writes), 2)
            with self.assertRaisesRegex(adapter.ExportError, 'previously exported discussion'):
                adapter.publish(self.args, path, body)
            with closing(self.board.connect()) as conn, conn:
                conn.execute('UPDATE goal_revisions SET title = ? WHERE goal_id = ? AND revision = 2',
                             ('Altered saved revision', self.ticket))
            with self.assertRaisesRegex(adapter.ExportError, 'differs from the selected saved revision'):
                adapter.publish(self.args, path, adapter.document(self.args))
            current = next(iter(files.values()))
            current['content'] = b64encode(b64decode(current['content']) + b'\nManual update.').decode()
            with self.assertRaisesRegex(adapter.ExportError, 'manual edits'):
                adapter.publish(self.args, path, enriched)
            self.assertEqual(len(writes), 2)
