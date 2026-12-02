"""Native comment replies retain their target through edits, deletion and migration."""
from contextlib import closing
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from board import Board


class ReplyTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.database = Path(directory.name) / 'board.sqlite3'
        self.board = Board(self.database)
        self.goal = self.board.propose('one', 'Question', 'Physics', 'Prompt', 'Check')
        self.parent = self.board.add_direction('one', self.goal, 'Original', author_login='first')

    def comments(self):
        goal = next(g for g in self.board.get()['goals'] if g['id'] == self.goal)
        return {c['id']: c for c in goal['directions']}

    def test_reply_to_reply_preserves_the_immediate_parent_across_restart(self):
        child = self.board.add_direction('two', self.goal, 'Reply', reply_to=self.parent)
        nested = self.board.add_direction('three', self.goal, 'Nested reply', reply_to=child, question_revision=1)
        self.board.edit_direction('two', child, 'Edited reply')
        self.board = Board(self.database)
        comments = self.comments()
        self.assertEqual(list(comments), [self.parent, child, nested])
        self.assertIsNone(comments[self.parent]['reply_to'])
        self.assertEqual(comments[child]['reply_to'], self.parent)
        self.assertEqual(comments[nested]['reply_to'], child)
        self.assertEqual(comments[nested]['question_revision'], 1)

    def test_parent_must_be_an_existing_comment_on_this_ticket(self):
        other = self.board.propose('two', 'Other', 'Physics', 'Scope', 'Check')
        foreign = self.board.add_direction('two', other, 'Other ticket')
        for invalid in (foreign, 'absent', True, '', [self.parent]):
            with self.subTest(parent=invalid), self.assertRaises(ValueError):
                self.board.add_direction('one', self.goal, 'Reply', reply_to=invalid)
        self.assertEqual(list(self.comments()), [self.parent])

    def test_deleted_ancestors_are_redacted_and_empty_branches_are_pruned(self):
        child = self.board.add_direction('two', self.goal, 'Reply', reply_to=self.parent)
        nested = self.board.add_direction('three', self.goal, 'Nested reply', reply_to=child)
        sibling = self.board.add_direction('four', self.goal, 'Other reply', reply_to=self.parent)
        self.board.vote('three', 'direction', self.parent, 1)
        with self.assertRaises(PermissionError):
            self.board.delete_direction('three', self.parent)
        self.board.delete_direction('one', self.parent)
        self.board.delete_direction('two', child)
        comments = self.comments()
        self.assertEqual(comments[nested]['reply_to'], child)
        self.assertEqual(comments[child]['reply_to'], self.parent)
        tombstone = comments[self.parent]
        self.assertTrue(tombstone['deleted'])
        self.assertEqual(tombstone['text'], '')
        self.assertIsNone(tombstone['author_login'])
        self.assertFalse(tombstone['can_delete'] or tombstone['can_edit'] or tombstone['likes'])
        with self.assertRaises(ValueError):
            self.board.add_direction('one', self.goal, 'Failed reply', reply_to=child)
        with self.assertRaises(KeyError):
            self.board.edit_direction('one', self.parent, 'Failed edit')
        with self.assertRaises(KeyError):
            self.board.vote('two', 'direction', self.parent, 1)
        targets = {r['target'] for r in self.board.question_activity()['records'] if r['kind'] == 'comment'}
        self.assertEqual(targets, {nested, sibling})
        self.board.delete_direction('three', nested)
        self.assertEqual(set(self.comments()), {self.parent, sibling})
        self.board.delete_direction('four', sibling)
        self.assertEqual(self.comments(), {})

    def test_migration_of_existing_comments(self):
        with closing(self.board.connect()) as connection, connection:
            connection.execute('CREATE TABLE old_directions (id TEXT PRIMARY KEY, goal_id TEXT REFERENCES goals(id), text TEXT)')
            connection.execute('INSERT INTO old_directions SELECT id, goal_id, text FROM directions')
            connection.execute('DROP TABLE directions')
            connection.execute('ALTER TABLE old_directions RENAME TO directions')
        self.board = Board(self.database)
        old = self.comments()[self.parent]
        self.assertEqual((old['text'], old['reply_to'], old['deleted']), ('Original', None, False))
        reply = self.board.add_direction('two', self.goal, 'New reply', reply_to=old['id'])
        self.assertEqual(self.comments()[reply]['reply_to'], self.parent)

    def test_sample_bylines_are_separate_from_verified_github_logins(self):
        seeded_goal = self.board.propose('preview-author:delta-phys', 'Sample', 'Physics', 'Prompt', 'Check')
        people = [('preview-author', None, 'arena-demo'),
                  ('preview-author:orbit-3', None, 'orbit-3'),
                  ('guest:orbit-3', None, None),
                  ('preview-author:', None, None),
                  ('preview-author:two:parts', None, None),
                  ('preview-author:bad handle', None, None),
                  ('preview-author:orbit-3', 'actual-login', None),
                  ('github:123', 'researcher', None)]
        previous = None
        ids = []
        for voter, verified, _ in people:
            previous = self.board.add_direction(voter, seeded_goal, 'Message', reply_to=previous, author_login=verified)
            ids.append(previous)
        self.board = Board(self.database)
        def seeded():
            return next(goal for goal in self.board.get()['goals'] if goal['id'] == seeded_goal)
        goal = seeded()
        self.assertEqual((goal['sample_author'], goal['author_login']), ('delta-phys', None))
        for (_, verified, sample), comment in zip(people, goal['directions'], strict=True):
            self.assertEqual((comment['sample_author'], comment['author_login']), (sample, verified))
        self.board.delete_direction('preview-author', ids[0])
        self.board = Board(self.database)
        hidden, child = seeded()['directions'][:2]
        self.assertIsNone(hidden['author_login'])
        self.assertIsNone(hidden['sample_author'])
        self.assertFalse(hidden['arena_authored'])
        self.assertEqual((child['reply_to'], child['sample_author']), (hidden['id'], 'orbit-3'))

    def test_revision_bylines_require_an_explicit_trusted_sample_editor(self):
        sample = self.board.propose('preview-author:delta', 'Sample', 'Physics', 'Prompt', 'Check')
        issue = self.board.propose('preview-author:delta', 'Imported', 'Physics', '', '',
                                   issue=(1, 'Issue', 'https://example.org/1'))
        self.assertIsNone(self.board.revisions(sample)[0]['sample_editor'])
        with closing(self.board.connect()) as connection, connection:
            connection.execute('UPDATE goal_revisions SET sample_editor = ?', ('editor-3',))
        self.assertEqual(self.board.revisions(sample)[0]['sample_editor'], 'editor-3')
        self.assertIsNone(self.board.revisions(self.goal)[0]['sample_editor'])
        self.assertIsNone(self.board.revisions(issue)[0]['sample_editor'])
        self.board.edit_goal('preview-author:delta', sample, 'Updated', 'Physics', 'New prompt', 'Check', revision=1)
        self.assertIsNone(self.board.revisions(sample)[0]['sample_editor'])
        with closing(self.board.connect()) as connection, connection:
            connection.execute("UPDATE goal_revisions SET editor_login = 'real-user' WHERE goal_id = ? AND revision = 1", (sample,))
            connection.execute("UPDATE goal_revisions SET sample_editor = 'bad handle' WHERE goal_id = ? AND revision = 2", (sample,))
        newest, older = Board(self.database).revisions(sample)
        self.assertIsNone(newest['sample_editor'])
        self.assertEqual((older['sample_editor'], older['editor_login']), (None, 'real-user'))
