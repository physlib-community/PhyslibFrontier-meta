"""Check Arena's HTTP guard ordering and the static boundary."""

from contextlib import closing, contextmanager
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

import test_goal_approval as fixture
from board import Board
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
        (self.path / "ticket-math.js").write_bytes(module)
        (self.path / "private.js").write_bytes(b"private")
        with self.serve(frontend_dir=self.path) as request:
            path = "/ticket-math.js?v=1"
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
