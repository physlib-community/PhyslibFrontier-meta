"""Exercise the downloadable client against the Arena HTTP service on loopback."""

from contextlib import closing
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import runpy
import stat
import subprocess
import sys
from threading import Thread
import unittest
from unittest.mock import patch

ARENA = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ARENA / "backend" / "tests"))
import test_goal_approval as fixture
from board import Board
from server import make_handler


REPORT = "/api/workers/report"
AUTO = "/api/workers/auto"


class AgentClientTests(unittest.TestCase):
    def setUp(self):
        self.host = fixture.GoalApprovalTests()
        self.host.setUp()
        self.addCleanup(self.host.doCleanups)
        self.author = self.host.session(fixture.AUTHOR)
        self.volunteer = self.host.session(fixture.MAINTAINER)
        self.reviewer = self.host.session(fixture.REVIEWER)
        self.state = self.host.path / "private" / "task.json"
        self.disconnect = None
        self.redirect = False
        self.redirect_requests = 0
        self.inspect_authenticated = False
        self.after_auto_list = None
        self.start()
        self.addCleanup(self.stop)

        fields = {**fixture.FIELDS, "roadmap": "1. Check the Ward identity.\n2. Check the boundary term."}
        self.goal = self.request("/api/goals", fields, cookie=self.author)["created"]
        self.request("/api/goals/queue", {"id": self.goal, "revision": 1, "queued": True},
                     cookie=self.volunteer)
        script = self.request("/arena-agent.py")
        self.assertTrue(script.startswith(b"#!/usr/bin/env python3\n"))
        self.assertEqual(script, (ARENA / "public" / "arena-agent.py").read_bytes())
        self.request("/other/arena-agent.py", expected=404)
        self.client = self.host.path / "arena-agent.py"
        self.client.write_bytes(script)

    def start(self, *, read_only=False):
        trial = self
        handler = make_handler(
            Board(self.host.database), None, frontend_dir=ARENA / "public",
            auth=None if read_only else self.host.auth(), preview_writes=not read_only,
            public_origin=fixture.ORIGIN, maintainer_ids=() if read_only else fixture.MAINTAINERS,
        )

        class LoopbackHandler(handler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                if self.path.startswith("/arena/briefs/"):
                    trial.inspect_authenticated = bool(self.headers.get("Cookie") or self.headers.get("Authorization"))
                    self.path = self.path.removeprefix("/arena")
                super().do_GET()

            def do_POST(self):
                if self.path == "/arena" + REPORT:
                    if trial.redirect:
                        self.send_response(307)
                        self.send_header("Location", "/redirect-target")
                        self.end_headers()
                        return
                    self.path = REPORT
                if self.path == "/arena" + AUTO:
                    self.path = AUTO
                if self.path == "/redirect-target":
                    trial.redirect_requests += 1
                super().do_POST()

            def json(self, status, payload, *args, **kwargs):
                if self.path == AUTO and status == 200 and "tickets" in payload and trial.after_auto_list:
                    after_list, trial.after_auto_list = trial.after_auto_list, None
                    after_list()
                # Drop the response after the real worker code has committed.
                phase = "claim" if "token" in payload else payload.get("worker", {}).get("status")
                if self.path in (REPORT, AUTO) and status == 200 and phase == trial.disconnect and phase is not None:
                    trial.disconnect = None
                    self.close_connection = True
                    return
                super().json(status, payload, *args, **kwargs)

        if not hasattr(self, "port"):
            self.port = 0
        self.server = ThreadingHTTPServer(("127.0.0.1", self.port), LoopbackHandler)
        self.port = self.server.server_port
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def stop(self):
        self.server.shutdown()
        self.thread.join()
        self.server.server_close()

    def request(self, path, payload=None, *, cookie=None, token=None, expected=200):
        headers = {"Origin": fixture.ORIGIN}
        if cookie:
            headers["Cookie"] = cookie
        if token:
            headers["Authorization"] = f"Bearer {token}"
        body = None
        if payload is not None:
            body = json.dumps(payload).encode()
            headers["Content-Type"] = "application/json"
        with closing(HTTPConnection("127.0.0.1", self.port, timeout=5)) as connection:
            connection.request("POST" if body is not None else "GET", path, body, headers)
            response = connection.getresponse()
            raw = response.read()
            self.assertEqual(response.status, expected)
            return json.loads(raw) if response.headers.get_content_type() == "application/json" else raw

    def invite(self):
        return self.request("/api/workers/invite", {"goal_id": self.goal, "revision": 1},
                            cookie=self.volunteer, expected=201)

    def command(self, *args, ticket=None, expected=0, plain=False, env=None):
        result = subprocess.run(
            [sys.executable, "-B", str(self.client), "--state", str(self.state), *args],
            input=ticket + "\n" if ticket else "", text=True, capture_output=True, timeout=8, check=False, env=env,
        )
        for prefix in ("oracle_pair_", "oracle_pick_", "oracle_retry_", "oracle_worker_"):
            self.assertFalse(prefix in result.stdout or prefix in result.stderr, "Credential in CLI output")
        self.assertEqual(result.returncode, expected, result.stderr)
        if expected:
            return result.stderr
        return result.stdout if plain else json.loads(result.stdout)

    def claim(self, ticket, *, expected=0):
        return self.command("claim", "--url", f"http://127.0.0.1:{self.port}/arena{REPORT}",
                            "--name", "Local physics agent", "--ticket-stdin",
                            ticket=ticket, expected=expected)

    def workers(self):
        return self.request("/api/workers")

    def test_pick_refreshes_a_stale_checkpoint_and_recovers_a_lost_response(self):
        alternate = self.request("/api/goals", {**fixture.FIELDS, "title": "Alternate question"},
                                 cookie=self.author)["created"]
        self.request("/api/goals/queue", {"id": alternate, "revision": 1, "queued": True}, cookie=self.volunteer)
        self.request("/api/vote", {"kind": "goal", "id": self.goal, "value": 1}, cookie=self.reviewer)
        invite = self.request("/api/workers/auto-invite", {}, cookie=self.volunteer, expected=201)
        manual = self.request("/api/workers/invite", {"goal_id": self.goal, "revision": 1, "checkpoint": 1},
                              cookie=self.reviewer, expected=201)

        def take_first_checkpoint():
            self.request(REPORT, {"name": "Other agent", "status": "working"}, token=manual["pairing_code"])
            self.disconnect = "claim"

        self.after_auto_list = take_first_checkpoint
        self.assertIn("Run retry", self.command("pick", "--url", f"http://127.0.0.1:{self.port}/arena{AUTO}",
                                                "--name", "Local physics agent", "--ticket-stdin",
                                                ticket=invite["pairing_code"], expected=1))
        self.assertEqual(self.command("status")["status"], "claim-pending")
        worker, = [worker for worker in self.workers()["workers"] if worker["checkpoint"] == 2]

        self.stop()
        self.start()
        claim = self.command("retry")
        self.assertEqual(claim["worker"]["id"], worker["id"])
        self.assertEqual(claim["worker"]["goal_id"], self.goal)
        self.assertEqual(claim["worker"]["owner_github"], fixture.MAINTAINER[1])
        self.assertEqual(claim["checkpoint"], 2)
        self.assertIn("Assigned checkpoint 2. Check the boundary term.", claim["brief"])
        progress = self.command("progress", "--summary", "Checked the convention.")
        self.assertEqual(progress["worker"]["id"], worker["id"])
        self.assertEqual(len(self.workers()["workers"]), 2)

    def test_claim_and_terminal_report_recover_after_lost_responses(self):
        invite = self.invite()
        self.disconnect = "claim"
        self.assertIn("Run retry", self.claim(invite["pairing_code"], expected=1))
        self.assertEqual(self.command("status")["status"], "claim-pending")
        worker, = self.workers()["workers"]

        # Restart the backend as well as invoking a fresh Python client process.
        self.stop()
        self.start()
        claim = self.command("retry")
        self.assertEqual(claim["worker"]["id"], worker["id"])
        self.assertEqual(claim["worker"]["owner_github"], fixture.MAINTAINER[1])
        self.assertEqual(claim["revision"], 1)
        self.assertEqual(claim["brief"], invite["brief"])
        self.assertEqual(stat.S_IMODE(self.state.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.state.parent.stat().st_mode), 0o700)
        local = json.loads(self.state.read_text())
        self.assertTrue("token" in local and "claim" not in local)
        self.assertEqual(claim["worker"]["total_steps"], 2)
        self.disconnect = "working"
        self.assertIn("Run retry", self.command("progress", "--steps-complete", "1",
                                                "--summary", "Checked the Ward identity.", expected=1))
        self.assertEqual(self.command("status")["pending_status"], "progress")
        first_events = self.workers()["events"]
        progress = self.command("retry")
        self.assertEqual(progress["worker"]["completed_steps"], 1)
        self.assertEqual(progress["worker"]["summary"], "Checked the Ward identity.")
        heartbeat = self.command("progress")["worker"]
        self.assertEqual((heartbeat["status"], heartbeat["completed_steps"]), ("working", 1))
        self.assertEqual(first_events, self.workers()["events"])

        self.disconnect = "evidence-ready"
        self.assertIn("Run retry", self.command("submit", "--summary", "Checked the conformal limit.",
                                                "--steps-complete", "2", "--evidence-url",
                                                "https://github.com/physlib/check", expected=1))
        pending = self.command("status")
        self.assertEqual(pending["pending_status"], "evidence-ready")
        self.assertEqual(json.loads(self.state.read_text())["pending_report"]["completed_steps"], 2)
        self.assertIn("Run retry", self.command("stop", expected=1))
        remote = self.workers()
        final = self.command("retry")
        self.assertEqual(self.workers()["events"], remote["events"])
        self.assertEqual(final["worker"]["summary"], "Checked the conformal limit.")
        self.assertEqual(final["worker"]["completed_steps"], 2)
        self.assertEqual(final["worker"]["evidence_url"], "https://github.com/physlib/check")
        self.assertFalse("token" in json.loads(self.state.read_text()))
        self.assertIn("has ended", self.command("progress", expected=1))

        self.request("/api/workers/review", {
            "goal_id": self.goal, "revision": 1, "worker_id": worker["id"],
            "decision": "request-changes", "reason": "Include the boundary term.", "previous_review_id": None,
        }, cookie=self.reviewer)
        self.state = self.state.with_name("next.json")
        followup = self.claim(self.invite()["pairing_code"])
        self.assertNotEqual(followup["worker"]["id"], worker["id"])
        self.assertEqual(followup["previous_submission"]["reason"], "Include the boundary term.")
        self.assertIn("summary", self.command("submit", "--steps-complete", "1", expected=1))
        self.assertIn("nonnegative", self.command("progress", "--steps-complete", "-1", expected=2))
        stopped = self.command("stop", "--steps-complete", "0", "--summary", "Ending without a result.")
        self.assertEqual(stopped["worker"]["status"], "done")
        self.assertEqual(stopped["worker"]["completed_steps"], 0)
        self.assertIsNone(stopped["worker"]["evidence_url"])
        self.assertFalse("token" in json.loads(self.state.read_text()))

    def test_refuses_insecure_private_state_and_does_not_follow_redirects(self):
        invite = self.invite()
        self.redirect = True
        self.assertIn("redirected", self.claim(invite["pairing_code"], expected=1))
        self.assertEqual(self.redirect_requests, 0)
        self.assertEqual(self.workers()["workers"], [])
        self.state.chmod(0o644)
        self.assertIn("owner-only", self.command("retry", expected=1))
        self.state.chmod(0o600)
        self.redirect = False
        self.assertEqual(self.command("retry")["worker"]["goal_id"], self.goal)

    def test_inspect_public_brief_without_local_state_on_read_only_host(self):
        path = f"/briefs/{self.goal}.txt?revision=1"
        self.stop()
        self.start(read_only=True)
        expected = self.request(path).decode()
        brief_url = f"http://127.0.0.1:{self.port}/arena{path}"
        self.assertEqual(self.command("inspect", brief_url, plain=True), expected)
        self.assertIn("1. Check the Ward identity.", expected)
        self.assertFalse(self.inspect_authenticated)
        self.assertFalse(self.state.parent.exists())
        self.assertIn("brief URL", self.command("inspect", brief_url + "&unexpected=query", expected=1))

    def test_draft_roadmap_from_pinned_read_only_brief_without_claiming(self):
        self.stop()
        self.start(read_only=True)
        path = f"/briefs/{self.goal}.txt?revision=1&view=roadmap"
        url = f"http://127.0.0.1:{self.port}/arena{path}"
        self.assertIn("public task brief URL", self.command("inspect", url, expected=1))
        self.assertIn("revision-pinned roadmap brief URL",
                      self.command("draft-roadmap", "--url", url.split("?", 1)[0], expected=1))

        executable = self.host.path / "codex"
        executable.write_text(f"#!{sys.executable}\n" + """
import json
import os
from pathlib import Path
import sys

args = sys.argv[1:]
assert "OPENAI_API_KEY" not in os.environ
Path(os.environ["ARENA_TEST_CAPTURE"]).write_text(json.dumps({
    "arguments": args, "prompt": sys.stdin.read(), "cwd": str(Path.cwd()),
}))
Path(args[args.index("--output-last-message") + 1]).write_text(os.environ["ARENA_TEST_DRAFT"])
print("Codex progress should not appear in the roadmap.")
""")
        executable.chmod(0o700)
        capture = self.host.path / "capture.json"
        markdown = "# Approach\nTest the stated identity.\n\n# Steps\n1. Check the conventions.\n\n# Acceptance criteria\nCompare with the source.\n"
        env = {**os.environ, "PATH": str(self.host.path) + os.pathsep + os.environ["PATH"],
               "OPENAI_API_KEY": "test-only", "ARENA_TEST_CAPTURE": str(capture), "ARENA_TEST_DRAFT": markdown}
        self.assertEqual(self.command("draft-roadmap", "--url", url, env=env, plain=True), markdown)
        handoff = json.loads(capture.read_text())
        self.assertIn("Check the Ward identity.", handoff["prompt"])
        self.assertEqual(handoff["prompt"], self.request(path).decode())
        self.assertIn("read-only", handoff["arguments"])
        self.assertEqual(handoff["arguments"][-1], "-")
        self.assertTrue(Path(handoff["cwd"]).name.startswith("arena-roadmap-"))
        self.assertFalse(self.inspect_authenticated)
        self.assertFalse(self.state.parent.exists())
        self.assertEqual(self.workers()["workers"], [])

        for draft, error in (("# Steps\n1. Only steps.", "incomplete roadmap"),
                             (markdown + "x" * 20_000, "longer than 20,000 characters")):
            with self.subTest(error=error):
                self.assertIn(error, self.command("draft-roadmap", "--url", url, expected=1,
                                                  env={**env, "ARENA_TEST_DRAFT": draft}))


class PickWeightsTests(unittest.TestCase):
    def test_vote_weights_are_per_ticket_and_ignore_nonpositive_scores(self):
        client = runpy.run_path(str(ARENA / "public" / "arena-agent.py"))
        tickets = [
            {"goal_id": "negative", "revision": 1, "votes": -1, "checkpoints": [1]},
            {"goal_id": "first", "revision": 2, "votes": 2, "checkpoints": [1, 3, 4]},
            {"goal_id": "zero", "revision": 1, "votes": 0, "checkpoints": [1]},
            {"goal_id": "second", "revision": 3, "votes": 3, "checkpoints": []},
        ]
        selected = []
        for draw in range(5):
            with patch.object(client["secrets"], "randbelow", return_value=draw) as number:
                selected.append(client["pick_scope"](tickets))
                number.assert_called_once_with(5)
        self.assertEqual(selected, [
            {"goal_id": "first", "revision": 2, "checkpoint": 1},
            {"goal_id": "first", "revision": 2, "checkpoint": 1},
            *[{"goal_id": "second", "revision": 3}] * 3,
        ])
        with self.assertRaisesRegex(client["AgentError"], "No available ticket has a positive vote score"):
            client["pick_scope"]([tickets[0], tickets[2]])
