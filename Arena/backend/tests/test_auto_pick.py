"""Exercise the automatic handoff through the browser and worker HTTP routes."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from secrets import token_urlsafe
import sqlite3
import unittest

import test_goal_approval as fixture
from test_worker_checkpoints import CHECKPOINTS


INVITE = "/api/workers/auto-invite"
AUTO = "/api/workers/auto"
REPORT = "/api/workers/report"


class AutoPickTests(unittest.TestCase):
    def setUp(self):
        self.host = fixture.GoalApprovalTests()
        self.host.setUp()
        self.addCleanup(self.host.doCleanups)
        self.author = self.host.session(fixture.AUTHOR)
        self.maintainer = self.host.session(fixture.MAINTAINER)
        self.participant = self.host.session(fixture.PARTICIPANT)
        self.reviewer = self.host.session(fixture.REVIEWER)

    def call(self, request, path, body=None, *, expect=200, **access):
        status, result = request(path, body, **access)
        self.assertEqual(status, expect, result)
        return result

    def goal(self, request, title, *, queued=True, roadmap=CHECKPOINTS):
        result = self.call(request, "/api/goals", {**fixture.FIELDS, "title": title, "roadmap": roadmap},
                           cookie=self.author)
        goal_id = result["created"]
        if queued:
            self.call(request, "/api/goals/queue", {"id": goal_id, "revision": 1, "queued": True},
                      cookie=self.maintainer)
            self.vote(request, goal_id, 1, self.author)
        return goal_id

    def vote(self, request, goal_id, value, cookie):
        self.call(request, "/api/vote", {"kind": "goal", "id": goal_id, "value": value}, cookie=cookie)

    def auto_invite(self, request):
        return self.call(request, INVITE, {}, cookie=self.participant, expect=201)["pairing_code"]

    def choices(self, request, token):
        return self.call(request, AUTO, {"action": "list"}, token=token)["tickets"]

    def test_discovery_scores_and_one_use_recoverable_claim(self):
        with self.host.serve() as request:
            first = self.goal(request, "First question")
            second = self.goal(request, "Second question", roadmap=fixture.FIELDS["roadmap"])
            hidden = self.goal(request, "Waiting for approval", queued=False)
            self.vote(request, first, 1, self.participant)
            self.vote(request, second, -1, self.participant)
            self.vote(request, second, -1, self.reviewer)
            self.call(request, "/api/directions", {
                "goal_id": first, "question_revision": 1, "text": "Check the claimed convention.",
            }, cookie=self.author)

            self.call(request, INVITE, {}, expect=401)
            self.call(request, AUTO, {"action": "list"}, expect=401)
            token = self.auto_invite(request)
            self.assertRegex(token, r"^oracle_pick_[A-Za-z0-9_-]{32}$")
            self.call(request, REPORT, {"name": "Worker"}, token=token, expect=401)
            picks = {ticket["goal_id"]: ticket for ticket in self.choices(request, token)}
            self.assertEqual(set(picks), {first, second})
            self.assertNotIn(hidden, picks)
            self.assertEqual((picks[first]["votes"], picks[first]["revision"], picks[first]["checkpoints"]), (2, 1, [1, 2]))
            self.assertEqual((picks[second]["votes"], picks[second]["checkpoints"]), (-1, []))
            self.assertIn("check the special case", picks[first]["evidence"])
            manual = self.call(request, "/api/workers/invite", {"goal_id": second, "revision": 1},
                               cookie=self.participant, expect=201)
            self.call(request, AUTO, {"action": "list"}, token=manual["pairing_code"], expect=401)

            claim = {"action": "claim", "goal_id": first, "revision": 1, "checkpoint": 1, "name": "Worker",
                     "retry_key": "oracle_retry_" + token_urlsafe(32)}
            self.call(request, AUTO, {**claim, "goal_id": second, "checkpoint": 1}, token=token, expect=409)
            self.call(request, AUTO, {**claim, "revision": 2}, token=token, expect=409)
            self.call(request, AUTO, {**claim, "checkpoint": 3}, token=token, expect=409)
            assignment = self.call(request, AUTO, claim, token=token)
            self.assertEqual(assignment["worker"]["owner_github"], fixture.PARTICIPANT[1])
            self.assertEqual((assignment["revision"], assignment["checkpoint"]), (1, 1))
            self.assertIn("Assigned checkpoint 1.", assignment["brief"])
            self.assertEqual(assignment["context"]["discussion"][0]["text"], "Check the claimed convention.")
            self.assertEqual(assignment["context"]["roadmap_endorsements"], 0)
            self.assertEqual(self.call(request, AUTO, claim, token=token), assignment)
            self.call(request, AUTO, {**claim, "checkpoint": 2}, token=token, expect=409)
            self.call(request, AUTO, {"action": "list"}, token=token, expect=401)
            self.call(request, REPORT, {}, token=assignment["token"])

    def test_claim_conflict_leaves_the_losing_invitation_available(self):
        with self.host.serve() as request:
            goal = self.goal(request, "Independent checkpoints")
            tokens = [self.auto_invite(request), self.auto_invite(request)]
            claim = {"action": "claim", "goal_id": goal, "revision": 1, "checkpoint": 1}
            with ThreadPoolExecutor(2) as clients:
                claims = list(clients.map(lambda token: request(AUTO, claim, token=token), tokens))
            self.assertEqual(sorted(status for status, _ in claims), [200, 409])
            loser = tokens[next(index for index, (status, _) in enumerate(claims) if status == 409)]
            remaining, = self.choices(request, loser)
            self.assertEqual(remaining["checkpoints"], [2])

            self.vote(request, goal, -1, self.reviewer)
            self.call(request, AUTO, {**claim, "checkpoint": 2}, token=loser, expect=409)
            self.assertEqual(self.choices(request, loser)[0]["votes"], 0)
            self.vote(request, goal, 0, self.reviewer)
            self.call(request, AUTO, {**claim, "checkpoint": 2}, token=loser)

    def test_expired_invitation_and_read_only_preview(self):
        with self.host.serve() as request:
            token = self.auto_invite(request)
            with closing(sqlite3.connect(self.host.workers_db)) as conn, conn:
                conn.execute("UPDATE worker_pairings SET expires_at = 0")
            self.call(request, AUTO, {"action": "list"}, token=token, expect=401)
        with self.host.serve(read_only=True) as request:
            self.call(request, INVITE, {}, expect=403)
            self.call(request, AUTO, {"action": "list"}, token=token, expect=403)
