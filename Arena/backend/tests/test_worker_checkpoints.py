"""Test individual checkpoint claims through Arena's normal HTTP routes."""

from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
import unittest

import test_goal_approval as fixture
from roadmap_progress import roadmap_checkpoints


CHECKPOINTS = """# Approach
Use the same source.

# Steps
1. Record inputs
Transcribe the table.

2. Check conventions
Read the sign convention.

3. Evaluate the result
Substitute both inputs.
Depends on 1, 2

4. **Verify the boundary.** Depending on steps 1–3, check the lowest value.

# Acceptance criteria
1. Record the result.
"""


class CheckpointTests(unittest.TestCase):
    def setUp(self):
        self.host = fixture.GoalApprovalTests()
        self.host.setUp()
        self.addCleanup(self.host.doCleanups)

    def call(self, request, path, body=None, *, expect=200, **access):
        status, result = request(path, body, **access)
        self.assertEqual(status, expect, result)
        return result

    def test_parser_uses_only_the_numbered_steps_section(self):
        steps = roadmap_checkpoints(CHECKPOINTS)
        self.assertEqual([s["depends_on"] for s in steps], [[], [], [1, 2], [1, 2, 3]])
        self.assertEqual(steps[3]["title"], "Verify the boundary.")
        self.assertNotIn("Record the result", str(steps))
        self.assertEqual(roadmap_checkpoints("1. First\nDepends on 2\n2. Second"), [])
        self.assertEqual(roadmap_checkpoints("1. First\n```\n2. Example\n```\n2. Second")[1]["title"], "Second")

    def test_hosted_checkpoint_dependencies_exclusivity_and_review_persist(self):
        author = self.host.session(fixture.AUTHOR)
        reviewer = self.host.session(fixture.MAINTAINER)
        claimant = self.host.session(fixture.REVIEWER)
        with self.host.serve() as request:
            goal = self.call(request, "/api/goals", {**fixture.FIELDS, "roadmap": CHECKPOINTS}, cookie=author)["created"]
            scope = {"goal_id": goal, "revision": 1}
            self.call(request, "/api/workers/invite", {**scope, "checkpoint": 1}, cookie=claimant, expect=409)
            self.call(request, "/api/goals/queue", {"id": goal, "revision": 1, "queued": True}, cookie=reviewer)

            def statuses():
                feed = self.call(request, "/api/workers")["checkpoints"][goal]
                self.assertEqual(feed["revision"], 1)
                return [step["state"] for step in feed["steps"]]

            def invite(checkpoint, expect=201):
                return self.call(request, "/api/workers/invite", {**scope, "checkpoint": checkpoint},
                                 cookie=claimant, expect=expect)

            def claim(invitation):
                return request("/api/workers/report", {"name": "Worker", "status": "working"},
                               token=invitation["pairing_code"])

            def submit(assignment, summary):
                return self.call(request, "/api/workers/report", {"status": "evidence-ready", "summary": summary},
                                 token=assignment["token"])["worker"]

            def review(worker, decision="accept", *, previous=None, cookie=reviewer, expect=200):
                return self.call(request, "/api/workers/review", {**scope, "worker_id": worker["id"],
                                 "decision": decision, "reason": "Checked by reviewer.",
                                 "previous_review_id": previous}, cookie=cookie, expect=expect)

            self.assertEqual(statuses(), ["available", "available", "blocked", "blocked"])
            board = self.call(request, "/api/board")["goals"][0]
            self.assertEqual(board["checkpoints"][2]["depends_on"], [1, 2])
            self.assertIn("Assigned checkpoint 3. Evaluate the result", self.call(
                request, f"/briefs/{goal}.txt?revision=1&checkpoint=3"))
            invite(True, expect=400)
            invite(3, expect=409)

            batches = [invite(1), invite(1), invite(2)]
            with ThreadPoolExecutor(max_workers=3) as pool:
                rows = list(pool.map(claim, batches))
            self.assertEqual(sorted(status for status, _ in rows), [200, 200, 409])
            assignments = {body["checkpoint"]: body for status, body in rows if status == 200}
            self.assertEqual(set(assignments), {1, 2})
            self.assertIn("Assigned checkpoint 1. Record inputs", assignments[1]["brief"])
            self.assertEqual(statuses(), ["in-progress", "in-progress", "blocked", "blocked"])
            self.call(request, "/api/workers/invite", scope, cookie=claimant, expect=409)

            first = submit(assignments[1], "Three terms were transcribed.")
            second = submit(assignments[2], "Signs were verified.")
            self.assertEqual(statuses(), ["pending-review", "pending-review", "blocked", "blocked"])
            invite(1, expect=409)
            review(first, cookie=claimant, expect=403)
            accepted = review(first)
            accepted_first = next(worker for worker in accepted["workers"] if worker["id"] == first["id"])
            self.assertEqual(statuses(), ["accepted", "pending-review", "blocked", "blocked"])
            review(second, "request-changes")
            self.assertEqual(statuses(), ["accepted", "available", "blocked", "blocked"])
            code, retry = claim(invite(2))
            self.assertEqual(code, 200, retry)
            self.assertEqual(retry["previous_submission"]["worker_id"], second["id"])
            self.assertEqual(retry["previous_submission"]["decision"], "request-changes")
            review(submit(retry, "Positive and negative terms verified."))
            self.assertEqual(statuses(), ["accepted", "accepted", "available", "blocked"])

            code, third = claim(invite(3))
            self.assertEqual(code, 200, third)
            self.assertEqual([row["checkpoint"] for row in third["prerequisite_evidence"]], [1, 2])
            review(first, "reopen", previous=accepted_first["reviews"][0]["id"], expect=409)
            review(submit(third, "The result is three."))
            code, fourth = claim(invite(4))
            self.assertEqual(code, 200, fourth)
            review(submit(fourth, "The boundary result is one."))
            self.assertEqual(statuses(), ["accepted"] * 4)

        with self.host.serve() as request:
            states = self.call(request, "/api/workers")["checkpoints"][goal]
            self.assertTrue(all(step["state"] == "accepted" for step in states["steps"]))
            invite(4, expect=409)

    def test_writable_preview_has_independent_checkpoint_review(self):
        make_handler = fixture.make_handler

        def preview(*args, **options):
            return make_handler(*args, **{**options, "auth": None, "public_origin": None, "maintainer_ids": ()})

        author = "oracle_voter=" + "a" * 32
        other = "oracle_voter=" + "b" * 32
        board = fixture.Board(self.host.database)
        goal = board.propose("arena-seed", **{**fixture.FIELDS, "roadmap": CHECKPOINTS}, queued=True)
        scope = {"goal_id": goal, "revision": 1}
        with patch.object(fixture, "make_handler", preview), self.host.serve() as request:
            invitation = self.call(request, "/api/workers/invite", {**scope, "checkpoint": 1},
                                   cookie=author, expect=201)
            claim = self.call(request, "/api/workers/report", {"name": "Researcher"},
                              token=invitation["pairing_code"])
            worker = self.call(request, "/api/workers/report", {"status": "evidence-ready", "summary": "Checked inputs."},
                               token=claim["token"])["worker"]
            verdict = {**scope, "worker_id": worker["id"], "decision": "accept",
                       "reason": "Independently checked inputs.", "previous_review_id": None}
            self.call(request, "/api/workers/review", verdict, cookie=author, expect=403)
            result = self.call(request, "/api/workers/review", verdict, cookie=other)
            self.assertEqual(result["checkpoints"][goal]["steps"][0]["state"], "accepted")


if __name__ == "__main__":
    unittest.main()
