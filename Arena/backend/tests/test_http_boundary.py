"""Check Arena's HTTP guard ordering and the upstream and static boundaries."""

from contextlib import closing, contextmanager
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call

import test_goal_approval as fixture
from board import Board
from github_issue_writes import IssueWriteError
from server import make_handler


class HTTPBoundaryTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name)
        self.board = Board(self.path / "board.sqlite3")

    @contextmanager
    def serve(self, **options):
        class QuietHandler(make_handler(self.board, **options)):
            def log_message(self, *args):
                pass

        with ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()

            def request(method, path, *, headers=None, body=None):
                with closing(HTTPConnection("127.0.0.1", server.server_port, timeout=5)) as client:
                    client.request(method, path, body=body, headers=headers or {})
                    response = client.getresponse()
                    data = response.read()
                    if data and response.headers.get_content_type() == "application/json":
                        data = json.loads(data)
                    return response.status, data, response.headers

            try:
                yield request
            finally:
                server.shutdown()
                thread.join()

    def test_write_guards_precede_body_validation(self):
        origin = {"Origin": fixture.ORIGIN}
        cross_site = {"Sec-Fetch-Site": "cross-site"}
        bearer = {"Authorization": "Bearer fixture"}
        auth = SimpleNamespace(user=Mock(return_value=None))
        with self.serve(auth=auth, public_origin=fixture.ORIGIN) as request:
            cases = (
                ("/api/unknown", cross_site, 404, "Page not found."),
                ("/api/workers/report", cross_site, 403, "Open the goal board to make changes."),
                ("/api/workers/report", {}, 401, "A worker credential is required."),
                ("/api/workers/report", bearer, 400, "Use a JSON request."),
                ("/api/goals/draft-agent", {}, 401, "An Arena draft ticket is required."),
                ("/api/issue-claims/release", {}, 401, "An Arena claim ticket is required."),
                ("/api/goals", {}, 403, "Open the Arena to make changes."),
            )
            for path, headers, status, message in cases:
                with self.subTest(path=path, headers=headers):
                    self.assertEqual(request("POST", path, headers=headers, body=b"!")[:2],
                                     (status, {"error": message}))
            auth.user.assert_not_called()
            self.assertEqual(request("POST", "/api/goals", headers=origin, body=b"!")[:2],
                             (401, {"error": "Sign in with GitHub to make changes."}))
        with self.serve(public_origin=fixture.ORIGIN, preview_writes=False) as request:
            path = "/api/workers/report"
            self.assertEqual(request("POST", path, headers=bearer, body=b"!")[:2],
                             (403, {"error": "Open the Arena to make changes."}))
            self.assertEqual(request("POST", path, headers={**bearer, **origin}, body=b"!")[:2],
                             (403, {"error": "This Arena is read-only."}))

    def test_issue_write_uses_the_verified_session_and_invalidates_on_success(self):
        auth = SimpleNamespace(user=Mock(return_value=SimpleNamespace(id="201")), can_write_issues=True,
                               issue_token=Mock(return_value=None))
        upstream = Mock()
        writer, detail = upstream.write, upstream.detail
        payload = {"source_id": "issue-83", "action": "comment", "body": "A test note."}
        headers = {"Origin": fixture.ORIGIN, "Cookie": "fixture=session", "Content-Type": "application/json"}
        path = "/api/issue-write"
        with self.serve(auth=auth, public_origin=fixture.ORIGIN, issue_detail=detail, issue_writer=writer) as request:
            self.assertEqual(request("POST", path, headers=headers, body=b"!")[:2],
                             (403, {"error": "Sign in again to write to GitHub."}))
            self.assertEqual(upstream.mock_calls, [])

            auth.issue_token.return_value = "fixture-app-token"
            writer.side_effect = IssueWriteError(409, "This issue changed. Reload it before editing.")
            body = json.dumps(payload).encode()
            self.assertEqual(request("POST", path, headers=headers, body=body)[:2],
                             (409, {"error": "This issue changed. Reload it before editing."}))
            writer.assert_called_once_with("issue-83", "comment", payload, "fixture-app-token")
            detail.invalidate.assert_not_called()

            upstream.reset_mock()
            writer.side_effect = None
            writer.return_value = {"ok": True}
            self.assertEqual(request("POST", path, headers=headers, body=body)[:2], (200, {"ok": True}))
            self.assertEqual(upstream.mock_calls, [
                call.write("issue-83", "comment", payload, "fixture-app-token"),
                call.detail.invalidate("issue-83"),
            ])
            auth.issue_token.assert_called_with("fixture=session")

    def test_public_agent_prompts_use_generic_ticket_context(self):
        with self.serve(public_origin=fixture.ORIGIN, preview_writes=False) as request:
            for view in ("roadmap", "draft"):
                with self.subTest(view=view):
                    status, body, headers = request("GET", f"/agent-prompts/{view}.txt")
                    self.assertEqual(status, 200)
                    self.assertEqual(headers.get_content_type(), "text/plain")
                    self.assertIn(b"<ticket ID>", body)
                    # The draft brief is material only: the drafting agent's instructions are its handoff.
                    self.assertEqual(b"# Acceptance criteria" in body, view == "roadmap")
                    self.assertEqual(b"follow your handoff" in body, view == "draft")

    def test_registered_frontend_module_serves_bytes_and_allows_revalidation(self):
        module = b"export const fixture = true;\n"
        (self.path / "github-issue-panel.js").write_bytes(module)
        (self.path / "private.js").write_bytes(b"private")
        with self.serve(frontend_dir=self.path) as request:
            path = "/github-issue-panel.js?v=1"
            status, body, headers = request("GET", path)
            self.assertEqual((status, body), (200, module))
            self.assertEqual(headers["Content-Type"], "text/javascript; charset=utf-8")
            self.assertEqual(headers["Cache-Control"], "public, no-cache")
            etag = headers["ETag"]
            self.assertTrue(etag.startswith('W/"'))
            status, body, headers = request("HEAD", path)
            self.assertEqual((status, body, headers["ETag"], headers["Content-Length"]),
                             (200, b"", etag, str(len(module))))
            status, body, headers = request("GET", path, headers={"If-None-Match": etag})
            self.assertEqual((status, body, headers["ETag"]), (304, b"", etag))
            self.assertEqual(request("GET", "/private.js")[:2], (404, {"error": "Page not found."}))

    def test_issue_assignment_rechecks_upstream_and_keeps_the_invited_brief(self):
        url = "https://github.com/leanprover-community/physlib/issues/83"
        goal = self.board.propose("contributor", "Check the limit", "Physics", "Compare normalizations.",
                                  "Check the special case.", issue=(83, "Physlib issue #83", url), queued=True)
        issue = {"title": "Upstream title", "body": "Original issue description", "url": url,
                 "state": "open", "assignees": []}
        detail = Mock()
        detail.get.return_value = {"issue": issue, "pull_requests": []}
        with self.serve(issue_detail=detail) as request:
            content = {"Content-Type": "application/json"}
            status, invite, _ = request("POST", "/api/workers/invite", headers=content,
                                        body=json.dumps({"goal_id": goal, "revision": 1}).encode())
            self.assertEqual(status, 201)
            self.assertIn("Original issue description", invite["brief"])

            claim_headers = {**content, "Authorization": f"Bearer {invite['pairing_code']}"}
            claim_body = json.dumps({"name": "Fixture worker", "status": "working"}).encode()
            path = "/api/workers/report"
            detail.get.side_effect = OSError("fixture upstream failure")
            self.assertEqual(request("POST", path, headers=claim_headers, body=claim_body)[:2],
                             (503, {"error": "Couldn’t verify the GitHub issue. Try again before claiming it."}))

            detail.get.side_effect = None
            detail.get.return_value["pull_requests"] = [{"state": "OPEN", "will_close": True}]
            self.assertEqual(request("POST", path, headers=claim_headers, body=claim_body)[:2],
                             (409, {"error": "This issue is already assigned, in review, or closed on GitHub."}))

            detail.get.return_value["pull_requests"][0]["will_close"] = False
            issue["body"] = "Updated issue description"
            status, claim, _ = request("POST", path, headers=claim_headers, body=claim_body)
            self.assertEqual(status, 200)
            self.assertEqual((claim["revision"], claim["brief"]), (1, invite["brief"]))
            self.assertEqual(detail.get.call_args_list, [call("issue-83")] * 4)
