"""Exercise the native approval and worker handoff through Arena's HTTP API."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from http.client import HTTPConnection
from http.cookies import SimpleCookie
from http.server import ThreadingHTTPServer
import json
import sqlite3
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Barrier, Thread
from types import SimpleNamespace
import unittest
from urllib.parse import parse_qs, urlencode, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from board import Board
from github_auth import FLOW_COOKIE, GithubAuth, PROFILE_URL, SESSION_COOKIE, TOKEN_URL
from server import goal_brief, make_handler
from workers import Workers


ORIGIN = "https://arena.invalid"
AUTHOR = (90000000000000000001, "arena-fixture-author")
MAINTAINER = (90000000000000000002, "arena-fixture-reviewer")
REVIEWER = (90000000000000000003, "arena-fixture-second-reviewer")
PARTICIPANT = (90000000000000000004, "arena-fixture-participant")
MAINTAINERS = tuple(str(account[0]) for account in (AUTHOR, MAINTAINER, REVIEWER))
FIELDS = {
    "title": "Check the conformal limit", "category": "Physics",
    "description": "Compare the two normalizations.",
    "evidence": "Give a derivation and check the special case.",
    "roadmap": "Start from the Ward identity.",
}


class GoalApprovalTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name)
        self.database = self.path / "board.sqlite3"
        self.workers_db = self.path / "board-workers.sqlite3"

    def auth(self, account=None, *, cookie_path="/"):
        def provider(request):
            if account is not None:
                if request.full_url == TOKEN_URL:
                    return {"access_token": "mock-provider-token"}
                if request.full_url == PROFILE_URL:
                    return dict(zip(("id", "login"), account))
            self.fail(f"Unexpected mock profile request to {request.full_url}")

        return GithubAuth(self.path / "auth.sqlite3", "fixture_client", "fixture_client_secret",
                          ORIGIN, cookie_path, request=provider)

    def session(self, account):
        auth = self.auth(account)
        location, flow_cookie = auth.start()
        state, = parse_qs(urlsplit(location).query)["state"]
        _, session_cookie = auth.complete(flow_cookie.split(";", 1)[0], state, "mock-code")
        return session_cookie.split(";", 1)[0]

    def upvote(self, request, goal_id, *sessions):
        for session in sessions:
            status, result = request("/api/vote", {"kind": "goal", "id": goal_id, "value": 1}, cookie=session)
            self.assertEqual(status, 200, result)

    @contextmanager
    def serve(self, *, maintainer_ids=MAINTAINERS, read_only=False, oauth_account=None, cookie_path="/"):
        task_sources = SimpleNamespace(assigned_issues=lambda: {"github_assigned": []})
        github_sources = SimpleNamespace(get=lambda: {})
        auth = None if read_only else self.auth(oauth_account, cookie_path=cookie_path)
        handler = make_handler(Board(self.database), None, auth=auth,
                               public_origin=ORIGIN, preview_writes=not read_only, cookie_path=cookie_path,
                               maintainer_ids=() if read_only else maintainer_ids,
                               task_sources=task_sources, github_sources=github_sources)

        class QuietHandler(handler):
            def log_message(self, *args):
                pass

        with ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()

            def request(path, payload=None, *, cookie=None, token=None, response_headers=False):
                headers = {"Origin": ORIGIN}
                if cookie is not None:
                    headers["Cookie"] = cookie
                if token is not None:
                    headers["Authorization"] = f"Bearer {token}"
                with closing(HTTPConnection("127.0.0.1", server.server_port, timeout=5)) as connection:
                    if payload is None:
                        connection.request("GET", path, headers=headers)
                    else:
                        headers["Content-Type"] = "application/json"
                        connection.request("POST", path, json.dumps(payload).encode(), headers)
                    response = connection.getresponse()
                    body = response.read().decode()
                    if response_headers:
                        return response.status, response.headers
                    if response.headers.get_content_type() == "application/json":
                        body = json.loads(body)
                    return response.status, body

            try:
                yield request
            finally:
                server.shutdown()
                thread.join()

    def assert_flow_cleared(self, header, mount):
        flow = SimpleCookie(header)[FLOW_COOKIE]
        self.assertEqual((flow.value, flow["max-age"], flow["path"]), ("", "0", mount))

    def test_oauth_returns_to_saved_fragment_on_success_and_cancellation(self):
        for mount in ("/", "/arena/"):
            with self.subTest(mount=mount), self.serve(oauth_account=AUTHOR, cookie_path=mount) as request:
                path = "#roadmap/goal-fixture/status"

                def start(destination=path):
                    status, headers = request("/auth/github/start?" + urlencode({"return": destination}),
                                              response_headers=True)
                    self.assertEqual(status, 303)
                    query = parse_qs(urlsplit(headers["Location"]).query)
                    self.assertEqual(query["redirect_uri"], [ORIGIN + mount + "auth/github/callback"])
                    state, = query["state"]
                    cookie = headers["Set-Cookie"].split(";", 1)[0]
                    return state, cookie

                def callback(state, cookie, **params):
                    return request("/auth/github/callback?" + urlencode({"state": state, **params}),
                                   cookie=cookie, response_headers=True)

                state, flow_cookie = start()
                status, headers = callback(state, "", code="mock-code", **{"return": path})
                self.assertEqual((status, headers["Location"]), (303, mount + "?sign-in=retry#goals"))
                status, headers = callback(state, flow_cookie, code="mock-code")
                self.assertEqual((status, headers["Location"]), (303, mount + path))
                session, cleared = headers.get_all("Set-Cookie")
                self.assert_flow_cleared(cleared, mount)
                self.assertTrue(session.startswith(SESSION_COOKIE + "="))
                self.assertEqual(request("/api/access", cookie=session.split(";", 1)[0])[1]["user"],
                                 {"login": AUTHOR[1]})

                for destination, expected in ((path, path), ("https://outside.invalid/#anything", "#goals")):
                    state, flow_cookie = start(destination)
                    status, headers = callback(state, flow_cookie, error="access_denied", error_description="provider text")
                    self.assertEqual((status, headers["Location"]), (303, mount + "?sign-in=retry" + expected))
                    cleared, = headers.get_all("Set-Cookie")
                    self.assert_flow_cleared(cleared, mount)
                    status, headers = callback(state, flow_cookie, code="mock-code")
                    self.assertEqual((status, headers["Location"]), (303, mount + "?sign-in=retry#goals"))

                state, flow_cookie = start()
                with closing(sqlite3.connect(self.path / "auth.sqlite3")) as conn, conn:
                    conn.execute("UPDATE oauth_flows SET expires_at = 0")
                status, headers = callback(state, flow_cookie, code="mock-code")
                self.assertEqual((status, headers["Location"]), (303, mount + "?sign-in=retry#goals"))

    def test_oauth_provider_failure_recovers_without_exposing_error_details(self):
        with self.serve(oauth_account=(0, "invalid-provider-account")) as request:
            path = "#roadmap/goal-fixture/2"
            status, headers = request("/auth/github/start?" + urlencode({"return": path}), response_headers=True)
            self.assertEqual(status, 303)
            state, = parse_qs(urlsplit(headers["Location"]).query)["state"]
            callback = "/auth/github/callback?" + urlencode({"state": state, "code": "mock-code"})
            status, headers = request(callback, cookie=headers["Set-Cookie"].split(";", 1)[0], response_headers=True)
            self.assertEqual((status, headers["Location"]), (303, "/?sign-in=retry" + path))
            cleared, = headers.get_all("Set-Cookie")
            self.assert_flow_cleared(cleared, "/")

    def test_profile_uses_session_identity_for_work_and_approval_permissions(self):
        author = self.session(AUTHOR)
        maintainer = self.session(MAINTAINER)
        claimant = self.session(PARTICIPANT)
        with self.serve() as request:
            self.assertEqual(request("/api/profile")[0], 401)
            status, created = request("/api/goals", FIELDS, cookie=author)
            self.assertEqual(status, 200, created)
            goal_id = created["created"]
            self.assertEqual(request("/api/profile", cookie=author)[1]["approvals"], [])
            moderator = request("/api/profile", cookie=maintainer)[1]
            self.assertEqual(moderator["role"], "Maintainer")
            self.assertEqual(moderator["approvals"], [])
            self.assertEqual(moderator["pending_reviews"], [])
            self.assertEqual(moderator["tasks"], [])
            status, response = request("/api/goals/submit-for-review", {"id": goal_id, "revision": 1}, cookie=author)
            self.assertEqual(status, 200, response)
            self.assertEqual(request("/api/profile", cookie=author)[1]["approvals"], [])
            moderator = request("/api/profile", cookie=maintainer)[1]
            self.assertEqual([row["id"] for row in moderator["approvals"]], [goal_id])
            self.assertEqual(request("/api/goals/queue", {"id": goal_id, "queued": True, "revision": 1},
                                     cookie=maintainer)[0], 200)
            status, invitation = request("/api/workers/invite", {"goal_id": goal_id, "revision": 1}, cookie=claimant)
            self.assertEqual(status, 201, invitation)
            status, claimed = request("/api/workers/report", {"name": "Test agent", "status": "working"},
                                      token=invitation["pairing_code"])
            self.assertEqual(status, 200, claimed)
            member = request("/api/profile", cookie=claimant)[1]
            self.assertEqual(member["role"], "Contributor")
            self.assertNotIn("approvals", member)
            self.assertNotIn("pending_reviews", member)
            self.assertEqual([row["name"] for row in member["assignments"]], ["Test agent"])
            self.assertEqual(member["tasks"], [])
            self.assertEqual(request("/api/profile", cookie=author)[1]["tasks"][0]["id"], goal_id)
            self.assertEqual(request("/api/profile", cookie=maintainer)[1]["reviews"][0]["decision"], "approve")
            status, updated = request("/api/workers/report", {"status": "evidence-ready", "summary": "Computed the limit."},
                                      token=claimed["token"])
            self.assertEqual(status, 200, updated)
            pending, = request("/api/profile", cookie=maintainer)[1]["pending_reviews"]
            self.assertEqual(pending, {"id": goal_id, "title": FIELDS["title"], "revision": 1,
                                       "date": updated["worker"]["updated_at"]})
            self.assertNotIn("pending_reviews", request("/api/profile", cookie=claimant)[1])
            status, reviewed = request("/api/workers/review", {
                "goal_id": goal_id, "revision": 1, "worker_id": claimed["worker"]["id"],
                "decision": "request-changes", "reason": "Document the assumptions.", "previous_review_id": None,
            }, cookie=maintainer)
            self.assertEqual(status, 200, reviewed)
            moderator = request("/api/profile", cookie=maintainer)[1]
            self.assertEqual(moderator["pending_reviews"], [])
            self.assertEqual({row["decision"] for row in moderator["reviews"]}, {"approve", "request-changes"})
            renamed = self.session((PARTICIPANT[0], "new-fixture-login"))
            self.assertEqual(request("/api/profile", cookie=renamed)[1]["assignments"][0]["id"], goal_id)
            impostor = self.session((123456, PARTICIPANT[1]))
            self.assertEqual(request("/api/profile", cookie=impostor)[1]["assignments"], [])
        with self.serve(read_only=True) as request:
            self.assertEqual(request("/api/profile", cookie=maintainer)[0], 401)

    def test_review_submission_belongs_to_the_author_and_saved_revision(self):
        author = self.session(PARTICIPANT)
        maintainer = self.session(MAINTAINER)
        submit_path = "/api/goals/submit-for-review"
        with self.serve() as request:
            status, response = request("/api/goals", {**FIELDS, "evidence": "", "roadmap": ""}, cookie=author)
            self.assertEqual(status, 200, response)
            goal_id = response["created"]
            submit = {"id": goal_id, "revision": 1}
            self.assertTrue(response["goals"][0]["can_submit_for_review"])
            self.assertEqual(request(submit_path, submit)[0], 401)
            self.assertEqual(request(submit_path, submit, cookie=maintainer)[0], 403)
            self.assertEqual(request(submit_path, {"id": goal_id}, cookie=author)[0], 400)
            self.assertEqual(request(submit_path, submit, cookie=author)[0], 400)

            self.upvote(request, goal_id, author, maintainer)
            first_draft = {**FIELDS, **submit, "roadmap": "1. Derive it.\n# Acceptance criteria\nCheck the special case."}
            status, response = request("/api/goals/draft", first_draft, cookie=maintainer)
            self.assertEqual(status, 200, response)
            self.assertEqual(request(submit_path, submit, cookie=author)[0], 409)
            submit["revision"] = 2
            status, response = request(submit_path, submit, cookie=author)
            self.assertEqual(status, 200, response)
            pending, = response["goals"]
            submitted_at = pending["review_submitted_at"]
            self.assertTrue(submitted_at)
            self.assertFalse(pending["can_submit_for_review"])
            self.assertFalse(pending["queued"])
            self.assertIsNone(pending["approval"])
            retry = request(submit_path, submit, cookie=author)
            self.assertEqual(retry[0], 200)
            self.assertEqual(retry[1]["goals"][0]["review_submitted_at"], submitted_at)
            approval = request("/api/profile", cookie=maintainer)[1]["approvals"]
            self.assertEqual(approval, [{"id": goal_id, "title": FIELDS["title"], "revision": 2, "date": submitted_at}])
            queue = {**submit, "queued": True}
            self.assertEqual(request("/api/goals/queue", queue, cookie=author)[0], 403)
            self.assertEqual(request("/api/workers/invite", {"goal_id": goal_id, "revision": 2}, cookie=author)[0], 409)

            status, response = request("/api/goals/edit-proposal", {
                **FIELDS, **submit, "description": "Check the updated prompt.",
            }, cookie=author)
            self.assertEqual(status, 409, response)
            status, response = request("/api/goals/queue", queue, cookie=maintainer)
            self.assertEqual(status, 200, response)
            self.assertTrue(response["goals"][0]["queued"])
            self.assertEqual(response["goals"][0]["approval"]["revision"], 2)
            self.assertEqual(request("/api/profile", cookie=maintainer)[1]["approvals"], [])

    def test_proposer_can_return_an_unapproved_draft_and_keep_its_history(self):
        author, volunteer, maintainer, next_volunteer = (self.session(user) for user in
                                                        (AUTHOR, PARTICIPANT, MAINTAINER, REVIEWER))
        with self.serve() as request:
            proposal = {**FIELDS, "evidence": "", "roadmap": ""}
            status, created = request("/api/goals", proposal, cookie=author)
            self.assertEqual(status, 200, created)
            goal_id = created["created"]
            self.upvote(request, goal_id, volunteer, next_volunteer)
            draft = {"id": goal_id, "revision": 1, "description": "Check one case.",
                     "roadmap": "# Steps\n1. Derive it.\n\n# Acceptance criteria\nCheck the special case."}
            status, updated = request("/api/goals/draft", draft, cookie=volunteer)
            self.assertEqual(status, 200, updated)
            scope = {"id": goal_id, "revision": 2}
            request("/api/goals/submit-for-review", scope, cookie=author)
            self.assertTrue(request("/api/board", cookie=author)[1]["goals"][0]["can_return_to_proposal"])
            self.assertFalse(request("/api/board", cookie=maintainer)[1]["goals"][0]["can_return_to_proposal"])
            self.assertEqual(len(request("/api/profile", cookie=maintainer)[1]["approvals"]), 1)
            path = "/api/goals/return-to-proposal"
            self.assertEqual(request(path, scope, cookie=maintainer)[0], 403)
            self.assertEqual(request(path, {**scope, "revision": 1}, cookie=author)[0], 409)
            status, returned = request(path, scope, cookie=author)
            self.assertEqual(status, 200, returned)
            current, = returned["goals"]
            self.assertEqual(current["revision"], 3)
            self.assertEqual((current["description"], current["evidence"], current["roadmap"]),
                             (proposal["description"], "", ""))
            self.assertTrue(current["can_edit"])
            self.assertTrue(current["can_volunteer_draft"])
            self.assertEqual(request("/api/profile", cookie=maintainer)[1]["approvals"], [])
            revisions = request(f"/api/goals/revisions?id={goal_id}")[1]["revisions"]
            self.assertEqual([(row["revision"], row["description"]) for row in revisions],
                             [(3, proposal["description"]), (2, draft["description"]), (1, proposal["description"])])
            revised = {**draft, "revision": 3, "description": "Check both cases."}
            self.assertEqual(request("/api/goals/draft", revised, cookie=next_volunteer)[0], 200)
            scope["revision"] = 4
            queue = {**scope, "queued": True}
            status, approved = request("/api/goals/queue", queue, cookie=maintainer)
            self.assertEqual(status, 200, approved)
            self.assertFalse(approved["goals"][0]["can_return_to_proposal"])
            self.assertEqual(request(path, scope, cookie=author)[0], 409)
            self.assertEqual([row["author_login"] for row in approved["goals"][0]["draft_contributors"]],
                             [PARTICIPANT[1], REVIEWER[1]])

    def test_first_proposal_draft_wins_and_preserves_the_author(self):
        author = self.session(AUTHOR)
        volunteers = [self.session(user) for user in (PARTICIPANT, REVIEWER)]
        with self.serve() as request:
            status, created = request("/api/goals", {**FIELDS, "roadmap": ""}, cookie=author)
            self.assertEqual(status, 200, created)
            goal_id = created["created"]
            waiting, = request("/api/board")[1]["goals"]
            self.assertTrue(waiting["can_draft"])
            self.assertEqual(waiting["draft_contributors"], [])
            self.upvote(request, goal_id, *volunteers)
            path = "/api/goals/draft"
            proposal = {"id": goal_id, "revision": 1, "description": "Check the limit.",
                        "roadmap": "1. Derive it.\n\n# Acceptance criteria\nCompare the special case."}
            self.assertEqual(request(path, proposal)[0], 401)
            self.assertEqual(request(path, {**proposal, "revision": None}, cookie=volunteers[0])[0], 400)
            self.assertEqual(request(path, {**proposal, "roadmap": " "}, cookie=volunteers[0])[0], 400)
            barrier = Barrier(2)

            def save(index):
                barrier.wait(timeout=5)
                return request(path, {**proposal, "description": f"Draft prompt {index}."}, cookie=volunteers[index])

            with ThreadPoolExecutor(2) as clients:
                responses = list(clients.map(save, range(2)))
            self.assertEqual(sorted(status for status, _ in responses), [200, 409])
            winner = next(index for index, (status, _) in enumerate(responses) if status == 200)
            goal, = responses[winner][1]["goals"]
            self.assertEqual((goal["revision"], goal["description"], goal["roadmap"]),
                             (2, f"Draft prompt {winner}.", proposal["roadmap"]))
            self.assertEqual((goal["author_login"], goal["evidence"]), (AUTHOR[1], FIELDS["evidence"]))
            self.assertFalse(goal["can_draft"])
            self.assertFalse(goal["queued"])
            self.assertEqual(request(path, {**proposal, "revision": 2}, cookie=volunteers[winner])[0], 409)
            history = request(f"/api/goals/revisions?id={goal_id}")[1]["revisions"]
            volunteer_login = (PARTICIPANT, REVIEWER)[winner][1]
            self.assertEqual([row["editor_login"] for row in history], [volunteer_login, AUTHOR[1]])
            public, = request("/api/board")[1]["goals"]
            self.assertEqual(public["draft_contributors"], [{"author_login": volunteer_login, "sample_author": None}])
            self.assertEqual(history[1]["description"], FIELDS["description"])
            review = {"id": goal_id, "revision": 2}
            self.assertEqual(request("/api/goals/submit-for-review", review, cookie=volunteers[winner])[0], 403)
            self.assertEqual(request("/api/goals/submit-for-review", review, cookie=author)[0], 200)

    def test_proposal_without_evidence_uses_first_draft_acceptance_criteria(self):
        author = self.session(AUTHOR)
        volunteer = self.session(PARTICIPANT)
        maintainer = self.session(MAINTAINER)
        fields = {key: FIELDS[key] for key in ("title", "category", "description")}
        with self.serve() as request:
            status, created = request("/api/goals", fields, cookie=author)
            self.assertEqual(status, 200, created)
            goal_id = created["created"]
            self.assertEqual(created["goals"][0]["evidence"], "")
            self.upvote(request, goal_id, author, volunteer)
            roadmap = ("# Approach\nCheck the canonical normalization.\n\n"
                       "```markdown\n# Acceptance criteria\nAn example heading\n```\n\n"
                       "# Steps\n1. Compare both limits.\n\n"
                       "# Acceptance criteria\nShow the limits agree.\n- State the assumptions.\n\n# References\nA paper.")
            status, result = request("/api/goals/draft", {"id": goal_id, "revision": 1,
                                    "description": FIELDS["description"], "roadmap": roadmap}, cookie=volunteer)
            self.assertEqual(status, 200, result)
            self.assertEqual(result["goals"][0]["evidence"], "Show the limits agree.\n- State the assumptions.")
            review = {"id": goal_id, "revision": 2}
            self.assertEqual(request("/api/goals/submit-for-review", review, cookie=author)[0], 200)
            self.assertEqual(request("/api/goals/queue", {**review, "queued": True}, cookie=maintainer)[0], 200)

    def test_agent_draft_is_exclusive_retryable_and_credited_to_the_volunteer(self):
        author, volunteer, second_volunteer = (self.session(user) for user in (AUTHOR, PARTICIPANT, REVIEWER))
        invite_path, agent_path = "/api/goals/draft-invite", "/api/goals/draft-agent"
        claim = {"action": "claim"}
        submission = {"action": "submit", "folder": "QuantumMechanics",
                      "description": "Derive the classical limit of the result and check it against the known "
                                     "expression. State the regime in which the two agree.",
                      "roadmap": "# Approach\nTake the limit directly.\n\n# Steps\n1. Derive the limit\n"
                                 "Take the limit and compare it with the known expression.\n\n"
                                 "# Acceptance criteria\nShow agreement."}
        with self.serve() as request:
            fields = {key: FIELDS[key] for key in ("title", "category", "description")}
            goal_id = request("/api/goals", fields, cookie=author)[1]["created"]
            scope = {"id": goal_id, "revision": 1}
            self.assertEqual(request(invite_path, scope)[0], 401)
            self.upvote(request, goal_id, volunteer)
            board = request("/api/board")[1]
            self.assertEqual(board["draft_upvotes_required"], 2)
            self.assertFalse(board["goals"][0]["can_volunteer_draft"])
            self.assertEqual(request(invite_path, scope, cookie=volunteer)[0], 409)
            manual = {**scope, "description": submission["description"], "roadmap": submission["roadmap"]}
            self.assertEqual(request("/api/goals/draft", manual, cookie=author)[0], 409)
            self.upvote(request, goal_id, second_volunteer)
            self.assertTrue(request("/api/board")[1]["goals"][0]["can_volunteer_draft"])
            tokens = []
            for session in (volunteer, second_volunteer):
                status, data = request(invite_path, scope, cookie=session)
                self.assertEqual(status, 201, data)
                self.assertTrue(data["expires_at"])
                tokens.append(data["pairing_code"])
            self.assertEqual(request(agent_path, submission, token=tokens[0])[0], 409)
            self.assertEqual(request(agent_path, claim, cookie=volunteer)[0], 401)
            remove_support = {"kind": "goal", "id": goal_id, "value": 0}
            self.assertEqual(request("/api/vote", remove_support, cookie=second_volunteer)[0], 200)
            self.assertEqual(request(agent_path, claim, token=tokens[0])[0], 409)
            self.upvote(request, goal_id, second_volunteer)
            self.assertEqual(request("/api/directions", {"goal_id": goal_id, "question_revision": 1,
                                                        "text": "Compare both conventions."}, cookie=author)[0], 200)
            barrier = Barrier(2)

            def claim_draft(token):
                barrier.wait(timeout=5)
                return request(agent_path, claim, token=token)

            with ThreadPoolExecutor(2) as clients:
                responses = list(clients.map(claim_draft, tokens))
            self.assertEqual(sorted(status for status, _ in responses), [200, 409])
            winner = next(index for index, (status, _) in enumerate(responses) if status == 200)
            pinned = responses[winner][1]
            winning_token, losing_token = tokens[winner], tokens[1 - winner]
            winning_login = (PARTICIPANT, REVIEWER)[winner][1]
            self.assertIn("Compare both conventions.", pinned["brief"])
            self.assertEqual((pinned["goal_id"], pinned["revision"]), (goal_id, 1))
            self.assertEqual(request("/api/directions", {"goal_id": goal_id, "question_revision": 1,
                                                        "text": "Late comment."}, cookie=author)[0], 200)
            self.assertEqual(request(agent_path, claim, token=winning_token), (200, pinned))
            self.assertEqual(request(agent_path, submission, token=losing_token)[0], 409)
            self.assertEqual(request(invite_path, scope, cookie=author)[0], 409)
            self.assertEqual(request("/api/goals/draft", manual, cookie=author)[0], 409)
            self.assertEqual(request("/api/vote", remove_support, cookie=second_volunteer)[0], 200)
            claimed_goal, = request("/api/board")[1]["goals"]
            self.assertFalse(claimed_goal["can_volunteer_draft"])
            assignment = claimed_goal["draft_assignment"]
            self.assertEqual(assignment, {"author_login": winning_login, "expires_at": pinned["expires_at"]})
        with self.serve() as request:
            self.assertEqual(request(agent_path, claim, token=winning_token), (200, pinned))
            self.assertEqual(request(agent_path, {**submission, "description": winning_token}, token=winning_token)[0], 400)
            receipt = request(agent_path, submission, token=winning_token)[1]
            self.assertEqual({key: receipt[key] for key in ("goal_id", "revision", "status")},
                             {"goal_id": goal_id, "revision": 2, "status": "draft"})
            self.assertEqual([step["checkpoint"] for step in receipt["checkpoints"]], [1])
            self.assertEqual(request(agent_path, submission, token=winning_token), (200, receipt))
            self.assertEqual(request(agent_path, submission, token=winning_token), (200, receipt))
            self.assertEqual(request(agent_path, {**submission, "description": "Different"}, token=winning_token)[0], 409)
            drafted, = request("/api/board")[1]["goals"]
            self.assertIsNone(drafted["draft_assignment"])
            self.assertFalse(drafted["can_draft"])
            self.assertEqual(drafted["draft_contributors"], [{"author_login": winning_login, "sample_author": None}])
            self.assertEqual((drafted["author_login"], drafted["evidence"]), (AUTHOR[1], "Show agreement."))
        with self.serve(read_only=True) as request:
            self.assertEqual(request(agent_path, claim, token=winning_token)[0], 403)

    def test_draft_tickets_stop_at_both_expiry_and_proposal_revision_changes(self):
        author, volunteer = (self.session(user) for user in (AUTHOR, PARTICIPANT))
        invite_path, agent_path = "/api/goals/draft-invite", "/api/goals/draft-agent"
        with self.serve() as request:
            goal_id = request("/api/goals", {**FIELDS, "roadmap": ""}, cookie=author)[1]["created"]
            self.upvote(request, goal_id, author, volunteer)
            scope = {"id": goal_id, "revision": 1}
            expired = request(invite_path, scope, cookie=volunteer)[1]["pairing_code"]
            with closing(sqlite3.connect(self.database)) as conn, conn:
                conn.execute("UPDATE goal_draft_tickets SET expires_at = 0")
            self.assertEqual(request(agent_path, {"action": "claim"}, token=expired)[0], 410)
            pending = request(invite_path, scope, cookie=volunteer)[1]["pairing_code"]
            self.assertEqual(request(agent_path, {"action": "claim"}, token=pending)[0], 200)
            edit = {**scope, "title": FIELDS["title"], "description": "Scope changed."}
            self.assertEqual(request("/api/goals/edit-proposal", edit, cookie=author)[0], 200)
            self.assertEqual(request(agent_path, {"action": "claim"}, token=pending)[0], 409)
            self.assertEqual(request(invite_path, {**scope, "revision": 2}, cookie=volunteer)[0], 201)

    def test_invalid_first_draft_remains_a_proposal_until_criteria_are_supplied(self):
        author = self.session(AUTHOR)
        volunteer = self.session(PARTICIPANT)
        fields = {key: FIELDS[key] for key in ("title", "category", "description")}
        plans = (
            "# Steps\n1. Compare both limits.",
            "# Acceptance criteria\n" + "x" * 2501,
            "# Acceptance criteria\nOne claim.\n# Acceptance criteria\nAnother claim.",
        )
        with self.serve() as request:
            for roadmap in plans:
                with self.subTest(roadmap=roadmap[:50]):
                    goal_id = request("/api/goals", fields, cookie=author)[1]["created"]
                    self.upvote(request, goal_id, author, volunteer)
                    draft = {"id": goal_id, "revision": 1, "description": FIELDS["description"], "roadmap": roadmap}
                    status, result = request("/api/goals/draft", draft, cookie=volunteer)
                    self.assertEqual(status, 400, result)
                    self.assertIn("# Acceptance criteria", result["error"])
                    goal = next(row for row in request("/api/board", cookie=author)[1]["goals"] if row["id"] == goal_id)
                    self.assertEqual((goal["revision"], goal["evidence"], goal["roadmap"]), (1, "", ""))
                    self.assertTrue(goal["can_edit"])
                    self.assertEqual(request("/api/goals/draft", {
                        **draft, "roadmap": "# Steps\n1. Check the limit.\n# Acceptance criteria\nShow agreement.",
                    }, cookie=volunteer)[0], 200)
                    self.assertEqual(request("/api/goals/submit-for-review", {"id": goal_id, "revision": 2}, cookie=author)[0], 200)

    def test_proposal_draft_rejects_existing_review_and_upstream_tasks(self):
        author = self.session(AUTHOR)
        volunteer = self.session(PARTICIPANT)
        board = Board(self.database)
        source = board.propose("legacy", **{**FIELDS, "roadmap": ""},
                               issue=(123, "Upstream task", "https://github.com/leanprover-community/physlib/issues/123"))
        with self.serve() as request:
            status, created = request("/api/goals", {**FIELDS, "roadmap": ""}, cookie=author)
            self.assertEqual(status, 200, created)
            goal_id = created["created"]
            self.assertEqual(request("/api/goals/submit-for-review", {"id": goal_id, "revision": 1}, cookie=author)[0], 200)
            for id in (goal_id, source):
                self.assertEqual(request("/api/goals/draft", {"id": id, "revision": 1, **FIELDS}, cookie=volunteer)[0], 409)
            goals = request("/api/board")[1]["goals"]
            self.assertTrue(all(not goal["can_draft"] for goal in goals))

    def test_approval_is_separate_from_editing_discussion_and_votes(self):
        author = self.session(AUTHOR)
        maintainer = self.session(MAINTAINER)
        participant = self.session(PARTICIPANT)
        with self.serve() as request:
            self.assertEqual(request("/api/goals", {**FIELDS, "queued": True}, cookie=author)[0], 403)
            status, response = request("/api/goals", {**FIELDS, "roadmap": ""}, cookie=author)
            self.assertEqual(status, 200, response)
            goal_id = response["created"]
            draft, = response["goals"]
            self.assertTrue(draft["approval_required"])
            self.assertFalse(draft["can_approve"])
            self.assertFalse(draft["can_manage_queue"])
            self.assertFalse(draft["queued"])
            self.assertIsNone(draft["approval"])

            vote = {"kind": "goal", "id": goal_id, "value": 1}
            status, response = request("/api/vote", vote, cookie=participant)
            self.assertEqual(status, 200, response)
            voted, = response["goals"]
            self.assertEqual(voted["votes"], 1)
            self.assertFalse(voted["queued"])
            self.assertFalse(voted["can_approve"])
            self.assertIsNone(voted["approval"])

            queue = {"id": goal_id, "queued": True, "revision": 1}
            self.assertEqual(request("/api/goals/queue", queue)[0], 401)
            for session in (author, participant):
                self.assertEqual(request("/api/goals/queue", queue, cookie=session)[0], 403)
            self.assertEqual(request("/api/goals/queue", {**queue, "revision": None}, cookie=maintainer)[0], 400)
            self.assertEqual(request("/api/goals/edit-proposal", {**FIELDS, "id": goal_id}, cookie=author)[0], 400)
            self.assertEqual(request("/api/goals/edit-proposal", {**FIELDS, **queue}, cookie=participant)[0], 403)
            self.assertEqual(request("/api/goals/edit", {**FIELDS, **queue}, cookie=author)[0], 409)
            status, response = request("/api/board", cookie=maintainer)
            self.assertEqual(status, 200)
            self.assertTrue(response["goals"][0]["can_approve"])
            self.assertFalse(response["goals"][0]["can_edit"])

            brief_path = f"/briefs/{goal_id}.txt"
            invite = {"goal_id": goal_id, "revision": 1}
            self.assertEqual(request(brief_path)[0], 409)
            self.assertEqual(request("/api/workers/invite", invite, cookie=participant)[0], 409)
            new_prompt = "Derive the normalization from the Ward identity."
            self.upvote(request, goal_id, author)
            status, response = request("/api/goals/draft", {
                **FIELDS, "id": goal_id, "revision": 1, "description": new_prompt,
            }, cookie=participant)
            self.assertEqual(status, 200, response)
            self.assertEqual(response["goals"][0]["revision"], 2)
            self.assertEqual(request("/api/goals/queue", queue, cookie=maintainer)[0], 409)

            status, response = request("/api/goals/queue", {**queue, "revision": 2}, cookie=maintainer)
            self.assertEqual(status, 200, response)
            approved, = response["goals"]
            self.assertTrue(approved["queued"])
            self.assertFalse(approved["can_approve"])
            self.assertEqual(approved["revision"], 2)
            self.assertEqual(approved["votes"], 2)
            approval = approved["approval"]
            self.assertEqual(approval["revision"], 2)
            self.assertEqual(approval["approver_login"], MAINTAINER[1])
            self.assertTrue(approval["approved_at"])

            status, response = request("/api/directions", {
                "goal_id": goal_id, "question_revision": 2, "text": "Check the normalization convention.",
            }, cookie=participant)
            self.assertEqual(status, 200, response)
            self.assertEqual(response["goals"][0]["approval"], approval)
            status, response = request("/api/vote", {"kind": "goal", "id": goal_id, "value": 1}, cookie=participant)
            self.assertEqual(status, 200, response)
            self.assertEqual(response["goals"][0]["approval"], approval)
            self.assertEqual(response["goals"][0]["upvoters"], sorted((AUTHOR[1], PARTICIPANT[1])))
            self.assertEqual(request(brief_path + "?revision=1"), (200, draft["brief"]))
            self.assertEqual(request(brief_path + "?revision=2"), (200, approved["brief"]))
            self.assertEqual(request("/api/workers/invite", {"goal_id": goal_id}, cookie=participant)[0], 400)
            status, pending = request("/api/workers/invite", {**invite, "revision": 2}, cookie=participant)
            self.assertEqual(status, 201)
            self.assertEqual(pending["brief"], approved["brief"])

            edit = {
                **FIELDS, "id": goal_id, "revision": 2, "queued": True, "description": new_prompt,
                "roadmap": "Use the Ward identity, then take the conformal limit.",
            }
            self.assertEqual(request("/api/goals/edit", edit, cookie=participant)[0], 409)
            self.assertEqual(request("/api/goals/edit-proposal", edit, cookie=author)[0], 409)
            status, response = request("/api/goals/queue", {**queue, "queued": False, "revision": 2}, cookie=author)
            self.assertEqual(status, 200, response)
            current, = response["goals"]
            self.assertEqual(current["revision"], 3)
            self.assertFalse(current["queued"])
            self.assertIsNone(current["approval"])
            self.assertEqual(current["directions"][0]["question_revision"], 2)
            self.assertEqual(request("/api/workers/report", {"name": "Test worker"}, token=pending["pairing_code"])[0], 409)
            self.assertEqual(request(brief_path)[0], 409)

            status, response = request("/api/goals/queue", {**queue, "revision": 3}, cookie=maintainer)
            self.assertEqual(status, 200, response)
            approved_again, = response["goals"]
            self.assertEqual(approved_again["approval"]["revision"], 3)
            status, fresh = request("/api/workers/invite", {**invite, "revision": 3}, cookie=participant)
            self.assertEqual(status, 201)

        with self.serve() as request:
            status, response = request(f"/api/goals/revisions?id={goal_id}")
            self.assertEqual(status, 200)
            latest, previous, initial = response["revisions"]
            self.assertEqual(latest["approval"], approved_again["approval"])
            self.assertEqual(latest["editor_login"], AUTHOR[1])
            self.assertEqual(previous["approval"], approval)
            self.assertEqual(previous["editor_login"], PARTICIPANT[1])
            self.assertIsNone(initial["approval"])
            self.assertEqual(request("/api/workers/report", {"name": "Stale worker"}, token=pending["pairing_code"])[0], 409)
            status, claim = request("/api/workers/report", {"name": "Test worker"}, token=fresh["pairing_code"])
            self.assertEqual(status, 200)
            self.assertEqual(claim["revision"], 3)
            self.assertEqual(claim["brief"], approved_again["brief"])
            self.assertEqual(claim["worker"]["owner_github"], PARTICIPANT[1])
            self.assertEqual(request("/api/goals/edit", {
                **FIELDS, "id": goal_id, "revision": 3,
            }, cookie=author)[0], 409)
            self.assertEqual(request("/api/goals/queue", {**queue, "queued": False, "revision": 3}, cookie=maintainer)[0], 409)
            status, response = request("/api/workers/report", {"status": "working", "summary": "Check started."},
                                       token=claim["token"])
            self.assertEqual(status, 200)
            self.assertEqual(response["worker"]["revision"], 3)
            self.assertEqual(response["worker"]["summary"], "Check started.")
            self.assertEqual(request("/api/workers/report", {"name": "Duplicate worker"}, token=fresh["pairing_code"])[0], 401)

        with self.serve() as request:
            status, response = request("/api/workers")
            self.assertEqual(status, 200)
            worker, = response["workers"]
            self.assertEqual((worker["goal_id"], worker["revision"], worker["status"]), (goal_id, 3, "working"))
            self.assertEqual(response["events"][0]["summary"], "Check started.")

            # Simulate a missed heartbeat without sleeping through a real lease.
            with closing(sqlite3.connect(self.workers_db)) as conn, conn:
                conn.execute("UPDATE oracle_workers SET updated_at = 0 WHERE id = ?", (worker["id"],))
            status, response = request("/api/goals/queue", {**queue, "queued": False, "revision": 3}, cookie=maintainer)
            self.assertEqual(status, 200, response)
            withdrawn, = response["goals"]
            self.assertEqual(withdrawn["revision"], 4)
            self.assertFalse(withdrawn["queued"])
            self.assertIsNone(withdrawn["approval"])
            self.assertEqual(request("/api/workers/report", {"status": "evidence-ready"},
                                     token=claim["token"])[0], 410)
            self.assertEqual(request("/api/workers/invite", {**invite, "revision": 3}, cookie=participant)[0], 409)

    def test_legacy_queue_and_preapproval_invitations_do_not_authorize_hosted_dispatch(self):
        board = Board(self.database)
        goal_id = board.propose("preview-author", **FIELDS, queued=True)
        workers = Workers(self.workers_db)
        legacy = board.dispatchable_goal(goal_id, 1)
        old_invite = workers.invite(goal_id, brief=goal_brief(legacy), revision=1)["pairing_code"]
        unpinned = workers.invite(goal_id)["pairing_code"]
        maintainer = self.session(MAINTAINER)
        queue = {"id": goal_id, "queued": True, "revision": 1}

        with self.serve(read_only=True) as request:
            status, response = request("/api/board")
            self.assertEqual(status, 200)
            self.assertTrue(response["goals"][0]["queued"])
            self.assertFalse(response["goals"][0]["approval_required"])
            self.assertEqual(request("/api/goals/queue", queue, cookie=maintainer)[0], 403)
            self.assertEqual(request("/api/workers/report", {"name": "Worker"}, token=old_invite)[0], 403)

        with self.serve(maintainer_ids=()) as request:
            status, response = request("/api/board", cookie=maintainer)
            self.assertEqual(status, 200)
            self.assertFalse(response["goals"][0]["queued"])
            self.assertIsNone(response["goals"][0]["author_login"])
            self.assertEqual(request("/api/goals/queue", queue, cookie=maintainer)[0], 403)
            self.assertEqual(request("/api/workers/report", {"name": "Worker"}, token=old_invite)[0], 409)

        with self.serve() as request:
            self.assertEqual(request("/api/goals/queue", queue, cookie=maintainer)[0], 200)
            self.assertEqual(request("/api/workers/report", {"name": "Worker"}, token=old_invite)[0], 409)
            self.assertEqual(request("/api/workers/report", {"name": "Worker"}, token=unpinned)[0], 400)
            with closing(Board(self.database).connect()) as conn:
                approver, = conn.execute("SELECT approver_github_id FROM goal_approvals").fetchone()
                self.assertEqual(approver, str(MAINTAINER[0]))

    def test_concurrent_approvals_preserve_the_first_decision_and_pause_retires_the_invitation(self):
        author = self.session(AUTHOR)
        maintainer = self.session(MAINTAINER)
        reviewer = self.session(REVIEWER)
        participant = self.session(PARTICIPANT)
        with self.serve() as request:
            status, response = request("/api/goals", FIELDS, cookie=author)
            self.assertEqual(status, 200)
            goal_id = response["created"]
            queued = {"id": goal_id, "queued": True, "revision": 1}
            barrier = Barrier(2)

            def approve(cookie):
                barrier.wait(timeout=5)
                return request("/api/goals/queue", queued, cookie=cookie)

            with ThreadPoolExecutor(2) as clients:
                decisions = list(clients.map(approve, (maintainer, reviewer)))
            approvals = []
            for status, response in decisions:
                self.assertEqual(status, 200, response)
                approvals.append(response["goals"][0]["approval"])
            self.assertEqual(approvals[0], approvals[1])
            self.assertIn(approvals[0]["approver_login"], (MAINTAINER[1], REVIEWER[1]))

            invite = {"goal_id": goal_id, "revision": 1}
            status, old = request("/api/workers/invite", invite, cookie=participant)
            self.assertEqual(status, 201)
            pause = {**queued, "queued": False}
            self.assertEqual(request("/api/goals/queue", pause, cookie=participant)[0], 403)
            status, response = request("/api/goals/queue", pause, cookie=author)
            self.assertEqual(status, 200, response)
            paused, = response["goals"]
            self.assertFalse(paused["queued"])
            self.assertEqual(paused["revision"], 2)
            self.assertEqual(request("/api/goals/queue", queued, cookie=maintainer)[0], 409)
            self.assertEqual(request("/api/goals/queue", {**queued, "revision": 2}, cookie=maintainer)[0], 200)
            self.assertEqual(request("/api/workers/report", {"name": "Worker"}, token=old["pairing_code"])[0], 409)

    def test_concurrent_proposal_edit_and_draft_save_preserve_the_winning_revision(self):
        author = self.session(AUTHOR)
        volunteer = self.session(PARTICIPANT)
        with self.serve() as request:
            status, response = request("/api/goals", {**FIELDS, "roadmap": ""}, cookie=author)
            self.assertEqual(status, 200)
            goal_id = response["created"]
            self.upvote(request, goal_id, author, volunteer)
            draft = {**FIELDS, "id": goal_id, "revision": 1, "roadmap": "Use a sharper limiting argument."}
            edit = {**draft, "title": "Revised title", "description": "Revise the physics proposal.", "queued": True}
            barrier = Barrier(2)

            def change(path, payload, cookie):
                barrier.wait(timeout=5)
                return request(path, payload, cookie=cookie)

            with ThreadPoolExecutor(2) as clients:
                draft_save = clients.submit(change, "/api/goals/draft", draft, volunteer)
                proposal_save = clients.submit(change, "/api/goals/edit-proposal", edit, author)
                self.assertEqual(sorted((draft_save.result()[0], proposal_save.result()[0])), [200, 409])

            status, response = request("/api/board")
            self.assertEqual(status, 200)
            goal, = response["goals"]
            self.assertEqual(goal["revision"], 2)
            if proposal_save.result()[0] == 200:
                self.assertEqual((goal["title"], goal["description"], goal["roadmap"]),
                                 (edit["title"], edit["description"], ""))
                self.assertTrue(goal["can_draft"])
            else:
                self.assertEqual((goal["title"], goal["description"], goal["roadmap"]),
                                 (FIELDS["title"], draft["description"], draft["roadmap"]))
                self.assertFalse(goal["can_draft"])
            self.assertEqual(goal["evidence"], FIELDS["evidence"])
            self.assertFalse(goal["queued"])
            self.assertIsNone(goal["approval"])
            self.assertEqual(request(f"/briefs/{goal_id}.txt")[0], 409)
            self.assertEqual(request("/api/goals/edit-proposal", edit, cookie=author)[0], 409)


if __name__ == "__main__":
    unittest.main()
