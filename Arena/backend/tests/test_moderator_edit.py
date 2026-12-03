"""A maintainer can correct a draft before approving it; other people cannot."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_goal_approval as fixture


class ModeratorEditTests(unittest.TestCase):
    def test_maintainer_edits_a_submitted_draft_then_another_approves(self):
        host = fixture.GoalApprovalTests()
        host.setUp()
        self.addCleanup(host.doCleanups)
        author, maintainer, participant = (host.session(user) for user in
                                           (fixture.PARTICIPANT, fixture.MAINTAINER, fixture.AUTHOR))
        outsider = host.session((90000000000000000009, "arena-fixture-outsider"))
        with host.serve(maintainer_ids=(str(fixture.MAINTAINER[0]), str(fixture.REVIEWER[0]))) as request:
            def post(path, payload, cookie, status=200):
                code, data = request(path, payload, cookie=cookie)
                self.assertEqual(code, status, data)
                return data

            goal = post("/api/goals", fixture.FIELDS, author)["created"]
            post("/api/goals/submit-for-review", {"id": goal, "revision": 1}, author)
            edit = {"id": goal, "revision": 1, "title": fixture.FIELDS["title"], "category": fixture.FIELDS["category"],
                    "description": "Compare the two normalizations at leading order.",
                    "evidence": fixture.FIELDS["evidence"],
                    "roadmap": "# Steps\n1. State the identity.\n2. Compare the limit.\nDepends on 1"}
            # The proposer's draft is locked once submitted, and other people can never edit it.
            post("/api/goals/edit", edit, author, status=409)
            post("/api/goals/edit", edit, outsider, status=409)
            board = post("/api/goals/edit", edit, maintainer)
            saved = next(g for g in board["goals"] if g["id"] == goal)
            self.assertEqual((saved["revision"], saved["roadmap"], saved["queued"]), (2, edit["roadmap"], False))
            # The corrected draft is still waiting for approval, and the editing maintainer may approve it.
            self.assertIsNotNone(saved["review_submitted_at"])
            self.assertTrue(saved["can_approve"] and saved["can_edit_draft"])
            post("/api/goals/queue", {"id": goal, "revision": 1, "queued": True}, maintainer, status=409)
            board = post("/api/goals/queue", {"id": goal, "revision": 2, "queued": True}, maintainer)
            saved = next(g for g in board["goals"] if g["id"] == goal)
            self.assertTrue(saved["queued"])
            self.assertEqual([step["checkpoint"] for step in saved["checkpoints"]], [1, 2])
            # Approval ends the moderator's edit window.
            self.assertFalse(saved["can_edit_draft"])
            post("/api/goals/edit", {**edit, "revision": 2, "roadmap": "# Steps\n1. Other.\n"}, maintainer, status=409)


if __name__ == "__main__":
    unittest.main()
