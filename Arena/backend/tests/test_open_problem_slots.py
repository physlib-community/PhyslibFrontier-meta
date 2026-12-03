"""An open problem runs as live slots: a maintainer adds and retires checks, and review capacity caps claims."""

import unittest

import test_goal_approval as fixture


CHECKPOINTS = """# Approach
Compare two approaches.

# Steps
1. Decide the identity for small n
Deliver a derivation or a failing case.

2. Test the bound numerically
Deliver the table or the first violation.

3. Search for a counterexample
Report what was covered.
Depends on 1

# Acceptance criteria
Each check is decided within its stated scope, either way.
"""
RESULT = ("Claim: the identity holds for n <= 4. Assumptions: tree level, stated conventions. "
          "Artifact: Goals/x/Evidence/Check.lean. Checked: lake build. Does not show: n > 4. Next check: n = 5.")


class OpenProblemSlotTests(unittest.TestCase):
    def setUp(self):
        self.host = fixture.GoalApprovalTests()
        self.host.setUp()
        self.addCleanup(self.host.doCleanups)
        self.author, self.maintainer, self.participant, self.reviewer = (self.host.session(account) for account in (
            fixture.AUTHOR, fixture.MAINTAINER, fixture.PARTICIPANT, fixture.REVIEWER))

    def call(self, request, path, body=None, *, expect=200, **access):
        status, result = request(path, body, **access)
        self.assertEqual(status, expect, result)
        return result

    def goal(self, request, goal_type="open-problems"):
        goal_id = self.call(request, "/api/goals", {**fixture.FIELDS, "roadmap": CHECKPOINTS, "goal_type": goal_type},
                            cookie=self.author)["created"]
        self.call(request, "/api/goals/queue", {"id": goal_id, "revision": 1, "queued": True}, cookie=self.maintainer)
        return goal_id

    def board_goal(self, request, goal_id, cookie=None):
        return next(goal for goal in self.call(request, "/api/board", cookie=cookie)["goals"] if goal["id"] == goal_id)

    def claim(self, request, goal_id, number, cookie, *, expect=201):
        invite = self.call(request, "/api/workers/invite", {"goal_id": goal_id, "revision": 1, "checkpoint": number},
                           cookie=cookie, expect=expect)
        if expect != 201:
            return invite
        return self.call(request, "/api/workers/report", {"name": "Agent", "status": "working"},
                         token=invite["pairing_code"])

    def test_maintainer_keeps_three_checks_open_and_every_check_stands_alone(self):
        with self.host.serve() as request:
            goal = self.goal(request)
            seen = self.board_goal(request, goal, self.maintainer)
            self.assertTrue(seen["can_manage_checks"])
            self.assertFalse(self.board_goal(request, goal, self.participant)["can_manage_checks"])
            self.assertEqual([(step["checkpoint"], step["depends_on"], step["state"]) for step in seen["checkpoints"]],
                             [(1, [], "available"), (2, [], "available"), (3, [], "available")])
            check = {"id": goal, "revision": 1, "action": "add", "title": "Test the bound at L = 14",
                     "description": "Decide whether the gap stays above the bound. Deliver the table or the first failure."}
            self.call(request, "/api/goals/checks", check, cookie=self.participant, expect=403)
            self.call(request, "/api/goals/checks", check, cookie=self.maintainer, expect=409)
            retire = {"id": goal, "revision": 1, "action": "retire", "number": 3, "reason": "Superseded by the L = 14 test."}
            self.call(request, "/api/goals/checks", retire, cookie=self.maintainer)
            self.call(request, "/api/goals/checks", retire, cookie=self.maintainer, expect=409)
            self.call(request, "/api/goals/checks", check, cookie=self.maintainer)
            steps = self.board_goal(request, goal)["checkpoints"]
            self.assertEqual([(step["checkpoint"], step["title"]) for step in steps][-1], (4, "Test the bound at L = 14"))
            self.assertEqual([step["checkpoint"] for step in steps], [1, 2, 4])
            self.claim(request, goal, 3, self.participant, expect=409)
            self.claim(request, goal, 4, self.participant)
            self.call(request, "/api/goals/checks", {**retire, "number": 4}, cookie=self.maintainer, expect=409)

            other = self.goal(request, "established-results")
            self.assertNotIn("checks", self.board_goal(request, other))
            self.call(request, "/api/goals/checks", {**check, "id": other}, cookie=self.maintainer, expect=403)

    def test_result_form_review_brake_and_one_claim_per_person(self):
        with self.host.serve() as request:
            goal = self.goal(request)
            first = self.claim(request, goal, 1, self.participant)
            self.assertIn("How to work on this type of goal", first["brief"])
            self.claim(request, goal, 2, self.participant, expect=409)   # one open-problem claim per person
            evidence = "https://github.com/fixture/library/commit/" + "1" * 40
            submit = {"status": "evidence-ready", "evidence_url": evidence}
            refused = self.call(request, "/api/workers/report", {**submit, "summary": "It works."},
                                token=first["token"], expect=400)
            self.assertIn("Does not show", refused["error"])
            self.call(request, "/api/workers/report", {**submit, "summary": RESULT}, token=first["token"])
            second = self.claim(request, goal, 2, self.participant)
            self.call(request, "/api/workers/report", {**submit, "summary": RESULT}, token=second["token"])
            # Two results wait for a maintainer, so the third check takes no claim.
            self.assertIn("waiting", self.claim(request, goal, 3, self.reviewer, expect=409)["error"])
            self.call(request, "/api/workers/review", {
                "goal_id": goal, "revision": 1, "worker_id": first["worker"]["id"], "previous_review_id": None,
                "decision": "accept", "reason": "Checked the n <= 4 cases."}, cookie=self.reviewer)
            self.claim(request, goal, 3, self.reviewer)

    def test_a_comment_becomes_a_check_and_the_discussion_marks_it(self):
        with self.host.serve() as request:
            goal = self.goal(request)
            self.call(request, "/api/goals/checks", {"id": goal, "revision": 1, "action": "retire", "number": 3,
                                                     "reason": "Covered elsewhere."}, cookie=self.maintainer)
            text = "Is the bound saturated at length six? The table stops at five."
            self.call(request, "/api/directions", {"goal_id": goal, "question_revision": 1, "text": text},
                      cookie=self.participant)
            comment = self.board_goal(request, goal)["directions"][-1]["id"]
            add = {"id": goal, "revision": 1, "action": "add", "comment": comment}
            self.call(request, "/api/goals/checks", add, cookie=self.participant, expect=403)
            self.call(request, "/api/goals/checks", add, cookie=self.maintainer)
            seen = self.board_goal(request, goal)
            added = seen["checks"][-1]
            self.assertEqual((added["checkpoint"], added["title"]), (4, "Is the bound saturated at length six?"))
            self.assertEqual([event["label"] for event in seen["events"]],
                             ["Roadmap approved", "Check 3 retired", "Check 4 added"])

    def test_a_proposal_carries_an_optional_reference_link_into_the_brief(self):
        with self.host.serve() as request:
            fields = {**fixture.FIELDS, "evidence": "", "roadmap": "", "goal_type": "library-merging"}
            self.call(request, "/api/goals", {**fields, "reference": "http://example.org/lib"}, cookie=self.author, expect=400)
            for private in ("https://localhost:8443/x", "https://user:pw@example.org/x", "https://10.0.0.1/x"):
                self.call(request, "/api/goals", {**fields, "reference": private}, cookie=self.author, expect=400)
            goal = self.call(request, "/api/goals", {**fields, "reference": "https://example.org/lib"},
                             cookie=self.author)["created"]
            seen = self.board_goal(request, goal, self.author)
            self.assertEqual(seen["source"], {"label": "Reference", "url": "https://example.org/lib"})
            self.assertTrue(seen["can_edit"])   # a reference does not turn the proposal into a source ticket
            self.assertIn("Reference: https://example.org/lib", seen["brief"])
            self.call(request, "/api/goals/edit-proposal", {"id": goal, "revision": 1, "title": seen["title"],
                                                            "description": seen["description"], "reference": ""},
                      cookie=self.author)
            self.assertIsNone(self.board_goal(request, goal)["source"])

    def test_one_account_cannot_flood_the_board(self):
        with self.host.serve() as request:
            fields = {**fixture.FIELDS, "evidence": "", "roadmap": ""}
            goals = [self.call(request, "/api/goals", fields, cookie=self.participant)["created"] for _ in range(5)]
            refused = self.call(request, "/api/goals", fields, cookie=self.participant, expect=429)
            self.assertIn("5 proposals in the last hour", refused["error"])
            for _ in range(6):   # maintainers are not limited
                self.call(request, "/api/goals", fields, cookie=self.maintainer)
            comment = {"goal_id": goals[0], "question_revision": 1, "text": "A comment."}
            for _ in range(30):
                self.call(request, "/api/directions", comment, cookie=self.participant)
            self.call(request, "/api/directions", comment, cookie=self.participant, expect=429)
            self.call(request, "/api/directions", comment, cookie=self.maintainer)
            self.assertIn("reference material only", self.board_goal(request, goals[0])["brief"])

    def test_caps_hold_at_the_claim_and_an_open_problem_is_never_claimed_whole(self):
        with self.host.serve() as request:
            goal = self.goal(request)
            # Two invitations copied before either agent claims: the second claim is still refused.
            first, second = (self.call(request, "/api/workers/invite", {"goal_id": goal, "revision": 1, "checkpoint": n},
                                       cookie=self.participant, expect=201) for n in (1, 2))
            self.call(request, "/api/workers/report", {"name": "A", "status": "working"}, token=first["pairing_code"])
            refused = self.call(request, "/api/workers/report", {"name": "B", "status": "working"},
                                token=second["pairing_code"], expect=409)
            self.assertIn("already have an agent", refused["error"])
        with self.host.serve() as request:
            goal = self.goal(request)
            for number in (1, 2, 3):
                self.call(request, "/api/goals/checks", {"id": goal, "revision": 1, "action": "retire", "number": number,
                                                         "reason": "Replaced."}, cookie=self.maintainer)
            self.call(request, "/api/workers/invite", {"goal_id": goal, "revision": 1}, cookie=self.participant, expect=409)

    def test_an_approved_open_problem_keeps_its_revision_and_deleting_comments_does_not_reset_the_limit(self):
        with self.host.serve() as request:
            goal = self.goal(request)
            seen = self.board_goal(request, goal, self.maintainer)
            # Checks belong to the approved revision, and an approved ticket takes no further edits.
            self.call(request, "/api/goals/edit", {"id": goal, "revision": 1, "title": seen["title"] + " again",
                                                   "category": seen["category"], "description": seen["description"],
                                                   "evidence": seen["evidence"], "roadmap": seen["roadmap"]},
                      cookie=self.maintainer, expect=409)
            comment = {"goal_id": goal, "question_revision": 1, "text": "A comment."}
            for _ in range(30):
                posted = self.call(request, "/api/directions", comment, cookie=self.participant)["created"]
                self.call(request, "/api/directions/delete", {"id": posted}, cookie=self.participant)
            self.call(request, "/api/directions", comment, cookie=self.participant, expect=429)


if __name__ == "__main__":
    unittest.main()
