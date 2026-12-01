"""Public question history and provenance for a discussion entry."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from board import Board


class QuestionActivityTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.board = Board(Path(directory.name) / "board.sqlite3")
        self.goal = self.board.propose("voter-1", "Question", "Physics", "First scope", "Check")

    def test_editing_question_and_comment_keeps_the_starting_revision(self):
        self.board.edit_goal("voter-1", self.goal, "Revised question", "Physics", "Second scope", "Check", revision=1)
        # A draft can still cite the version its author actually read.
        entry = self.board.add_direction("voter-2", self.goal, "My approach", question_revision=1)
        self.board.edit_direction("voter-2", entry, "Revised approach")
        direction, = self.board.get()["goals"][0]["directions"]
        self.assertEqual(direction["question_revision"], 1)
        feed = self.board.question_activity()["records"]
        comment, = [item for item in feed if item["kind"] == "comment"]
        self.assertEqual((comment["target"], comment["edited"], comment["excerpt"]), (entry, 1, "Revised approach"))
        self.assertEqual({r["title"] for r in feed if r["kind"] == "revision"}, {"Question", "Revised question"})
        self.assertNotIn("voter-", str(feed))
        self.board.delete_direction("voter-2", entry)
        self.assertFalse(any(item["kind"] == "comment" for item in self.board.question_activity()["records"]))

    def test_unknown_revision_and_legacy_client(self):
        for value in (2, 2**63, True, 0):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.board.add_direction("voter-2", self.goal, "Bad reference", question_revision=value)
        self.board.add_direction("voter-2", self.goal, "Older client")
        self.assertIsNone(self.board.get()["goals"][0]["directions"][0]["question_revision"])
        with closing(self.board.connect()) as conn, conn:
            conn.execute("UPDATE goal_revisions SET saved_at=NULL")
        revision, = [r for r in self.board.question_activity()["records"] if r["kind"] == "revision"]
        self.assertIsNone(revision["recorded_at"])

    def test_issue_workspace_is_excluded_and_feed_is_bounded(self):
        issue = self.board.propose("voter-1", "Imported issue", "Physics", "", "", issue=(7, "Issue", "https://example.org/7"))
        self.board.add_direction("voter-1", issue, "Imported discussion")
        for number in range(22):
            self.board.add_direction("voter-1", self.goal, f"Comment {number}")
        result = self.board.question_activity()
        self.assertTrue(result["has_more"])
        self.assertEqual(len(result["records"]), 20)
        self.assertTrue(all(item["goal_id"] == self.goal for item in result["records"]))
