"""Serve Physlib Arena's data API and an optional local frontend checkout."""

import argparse
from hashlib import sha256
from http import HTTPStatus
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
from urllib.parse import parse_qs, unquote, urlsplit
import uuid

from arena_runtime import (
    ArenaRuntime, GITHUB_ACCOUNT_ID, TaskCatalogUnavailable, goal_brief, roadmap_brief,
    select_checkpoint, task_record_links,
)
from board import Board, DraftTicketError, GoalConflict, MAX_ROADMAP_CHARS, SourceVoteMoved
from frontier_activity import FrontierLibrary
from frontier_core import FrontierChanges, open_core
from github_auth import AuthError, GithubAuth
from arena_profile import save_profile_details
from preview_auth import MAINTAINER_IDS, PreviewAuth
from github_issue_writes import IssueWriteError
from issue_claims import IssueClaimError
from task_sources import TASK_FOLDERS, TASK_GOAL_TYPES, TASK_KINDS, TASK_SUBJECTS
from workers import WorkerError

ROOT = Path(__file__).resolve().parent
STATIC = {
    "/": ("index.html", "text/html"),
    "/about-arena-build.png": ("about-arena-build.png", "image/png"),
    "/about-ecosystem.png": ("about-ecosystem.png", "image/png"),
    "/home-studies.css": ("home-studies.css", "text/css"),
    "/home-library.svg": ("home-library.svg", "image/svg+xml"),
    "/splash-waves.css": ("splash-waves.css", "text/css"),
    "/splash-ripple.css": ("splash-ripple.css", "text/css"),
    "/splash-ripple.js": ("splash-ripple.js", "text/javascript"),
    "/waves.webp": ("waves.webp", "image/webp"),
    "/roadmap-light.webp": ("roadmap-light.webp", "image/webp"),
    "/roadmap-dark.webp": ("roadmap-dark.webp", "image/webp"),
    "/sample-library-prs.js": ("sample-library-prs.js", "text/javascript"),
    "/preview-roadmaps.js": ("preview-roadmaps.js", "text/javascript"),
    "/arena-profile.js": ("arena-profile.js", "text/javascript"),
    "/arena-guides.js": ("arena-guides.js", "text/javascript"),
    "/arena-team.js": ("arena-team.js", "text/javascript"),
    "/arena-team.css": ("arena-team.css", "text/css"),
    "/app.js": ("app.js", "text/javascript"),
    "/agent-choice.js": ("agent-choice.js", "text/javascript"),
    "/agent-guide.md": ("agent-guide.md", "text/markdown"),
    "/agent-guide.txt": ("agent-guide.txt", "text/plain"),
    "/arena-agent.py": ("arena-agent.py", "text/plain"),
    "/globe.js": ("globe.js", "text/javascript"),
    "/goal-demo.js": ("goal-demo.js", "text/javascript"),
    "/goal-demo-actions.js": ("goal-demo-actions.js", "text/javascript"),
    "/goal-workflow.js": ("goal-workflow.js", "text/javascript"),
    "/goal-workflow.css": ("goal-workflow.css", "text/css"),
    "/examples/wilson-line.lean": ("examples/wilson-line.lean", "text/plain"),
    "/ticket-results.js": ("ticket-results.js", "text/javascript"),
    "/ticket-math.js": ("ticket-math.js", "text/javascript"),
    "/vendor/mathjax/tex-mml-svg-mathjax-tex.js": ("vendor/mathjax/tex-mml-svg-mathjax-tex.js", "text/javascript"),
    "/vendor/mathjax/ui/safe.js": ("vendor/mathjax/ui/safe.js", "text/javascript"),
    "/vendor/mathjax/a11y/assistive-mml.js": ("vendor/mathjax/a11y/assistive-mml.js", "text/javascript"),
    "/vendor/mathjax/input/tex/extensions/boldsymbol.js": ("vendor/mathjax/input/tex/extensions/boldsymbol.js", "text/javascript"),
    "/vendor/mathjax/input/tex/extensions/braket.js": ("vendor/mathjax/input/tex/extensions/braket.js", "text/javascript"),
    "/ticket-discussion.js": ("ticket-discussion.js", "text/javascript"),
    "/roadmap-editor.js": ("roadmap-editor.js", "text/javascript"),
    "/ticket-reader.js": ("ticket-reader.js", "text/javascript"),
    "/github-issue-panel.js": ("github-issue-panel.js", "text/javascript"),
    "/issue-picker.js": ("issue-picker.js", "text/javascript"),
    "/physlib-navbar.js": ("physlib-navbar.js", "text/javascript"),
    "/physlib-navbar.css": ("physlib-navbar.css", "text/css"),
    "/physlib-theme.css": ("physlib-theme.css", "text/css"),
    "/workers-ui.js": ("workers-ui.js", "text/javascript"),
    "/vendor-globe/physlib-globe.js": ("vendor-globe/physlib-globe.js", "text/javascript"),
    "/vendor-globe/physlib-globe.css": ("vendor-globe/physlib-globe.css", "text/css"),
    "/fonts/geist-latin.woff2": ("fonts/geist-latin.woff2", "font/woff2"),
    "/fonts/geist-mono-latin.woff2": ("fonts/geist-mono-latin.woff2", "font/woff2"),
    "/fonts/OFL.txt": ("fonts/OFL.txt", "text/plain"),
    "/styles.css": ("styles.css", "text/css"),
}
# JSON can encode one non-BMP character as two six-byte escapes. The previous
# ticket limit covers the prompt, acceptance criteria and other fields.
MAX_TICKET_JSON_BYTES = 12 * MAX_ROADMAP_CHARS + 96 * 1024


class ArenaHandler(BaseHTTPRequestHandler):
    """Translate Arena HTTP requests and responses for a bound runtime."""

    def respond(self, status, mime_type, body, cookie=None, session_cookie=None, *, asset_tag=None):
        validators = self.headers.get("If-None-Match", "").split(",")
        if asset_tag and any(value.strip().removeprefix("W/") in (asset_tag, "*") for value in validators):
            status = HTTPStatus.NOT_MODIFIED
            body = b""
        self.send_response(status)
        binary = mime_type.startswith(("image/", "font/"))
        self.send_header("Content-Type", mime_type if binary else f"{mime_type}; charset=utf-8")
        if status != HTTPStatus.NOT_MODIFIED:
            self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "public, no-cache" if asset_tag else "no-store")
        if asset_tag:
            self.send_header("ETag", "W/" + asset_tag)
        self.send_header("X-Content-Type-Options", "nosniff")
        if cookie:
            flags = "; Secure" if self.runtime.public_origin else ""
            self.send_header("Set-Cookie", f"{self.voter_cookie_name}={cookie}; Path={self.voter_cookie_path}; HttpOnly; SameSite=Strict; Max-Age=31536000{flags}")
        if session_cookie:
            self.send_header("Set-Cookie", session_cookie)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def json(self, status, payload, cookie=None, session_cookie=None):
        self.respond(status, "application/json", json.dumps(payload).encode(), cookie, session_cookie)

    def log_request(self, code="-", size="-"):
        if unquote(urlsplit(self.path).path) == "/auth/github/callback":
            self.log_message('"%s /auth/github/callback %s" %s %s', self.command, self.request_version, code, size)
        else:
            super().log_request(code, size)

    def redirect(self, location, *cookies):
        self.send_response(HTTPStatus.SEE_OTHER)
        self.send_header("Location", location)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Length", "0")
        for cookie in filter(None, cookies):
            self.send_header("Set-Cookie", cookie)
        self.end_headers()

    def oauth(self, path, query):
        auth = self.runtime.auth
        if auth is None:
            return self.json(HTTPStatus.NOT_FOUND, {"error": "GitHub sign-in is not configured for this preview."})
        if self.command != "GET":
            return self.json(HTTPStatus.METHOD_NOT_ALLOWED, {"error": "Open this sign-in link in your browser."})
        starting = path == "/auth/github/start"
        try:
            params = parse_qs(query, keep_blank_values=True, max_num_fields=10)
        except ValueError:
            if starting:
                return self.json(HTTPStatus.BAD_REQUEST, {"error": "Invalid sign-in link."})
            return self.redirect(auth.retry_location(), auth.clear_flow_cookie())
        if starting:
            if self.headers.get("Sec-Fetch-Site") == "cross-site":
                return self.json(HTTPStatus.FORBIDDEN, {"error": "Open the Arena to sign in."})
            return self.redirect(*auth.start(params.get("return", [""])[0]))
        state = params.get("state", [])
        if len(state) != 1:
            return self.redirect(auth.retry_location(), auth.clear_flow_cookie())
        codes = params.get("code", [])
        code = codes[0] if len(codes) == 1 and "error" not in params else None
        try:
            location, session = auth.complete(self.headers.get("Cookie"), state[0], code)
        except AuthError as error:
            return self.redirect(auth.retry_location(error.return_hash), auth.clear_flow_cookie())
        return self.redirect(location, session, auth.clear_flow_cookie())

    def voter(self, user=None):
        if self.runtime.sign_in_required:
            return (user.voter if user else None), None
        try:
            cookie = SimpleCookie(self.headers.get("Cookie", ""))
            token = cookie.get(self.voter_cookie_name)
            if token and re.fullmatch(r"[a-f0-9]{32}", token.value):
                return token.value, None
        except CookieError:
            pass
        token = uuid.uuid4().hex
        return token, token

    def do_GET(self):
        arena = self.runtime
        board = arena.board
        url = urlsplit(self.path)
        path = unquote(url.path)
        if hasattr(arena.auth, "chooser") and self.headers.get("Host", "").startswith("localhost:"):
            # A preview session belongs to one address. Send the other spelling of this computer to it.
            return self.redirect(arena.public_origin + self.path)
        if path in {"/auth/github/start", "/auth/github/callback"}:
            return self.oauth(path, url.query)
        if path == "/auth/preview" and hasattr(arena.auth, "chooser"):
            # The test-person chooser exists only on a local preview, and answers only this computer.
            if self.headers.get("Host", "").rsplit(":", 1)[0] not in {"127.0.0.1", "localhost"}:
                return self.json(HTTPStatus.FORBIDDEN, {"error": "Preview sign-in works only on this computer."})
            hashes = parse_qs(url.query, max_num_fields=5).get("return", [""])
            return self.respond(HTTPStatus.OK, "text/html; charset=utf-8", arena.auth.chooser(hashes[0]).encode())
        if self.frontend_dir is not None and path in STATIC:
            name, mime_type = STATIC[path]
            asset = self.frontend_dir / name
            if asset.is_file():
                body = asset.read_bytes()
                tag = f'"{sha256(body).hexdigest()}"' if path != "/" else None
                return self.respond(HTTPStatus.OK, mime_type, body, asset_tag=tag)
        if path in {"/agent-prompts/roadmap.txt", "/agent-prompts/draft.txt"}:
            template = {
                "id": "<ticket ID>",
                "revision": "<revision number>",
                "title": "<ticket title>",
                "category": "<subfield>",
                "source": "<source reference>",
                "description": "<ticket text>",
                "evidence": "<requested evidence>",
                "roadmap": "<existing roadmap, if any>",
            }
            feedback = ["<relevant discussion and community feedback>"]
            plan = roadmap_brief(template, feedback, draft_prompt=path == "/agent-prompts/draft.txt")
            return self.respond(HTTPStatus.OK, "text/plain", plan.encode())
        if path == "/api/question-activity":
            return self.json(HTTPStatus.OK, board.question_activity())
        if path in ("/api/activity", "/api/timeline"):
            return self.json(HTTPStatus.OK, arena.activity())
        if path == "/api/board":
            user = arena.user(self.headers.get("Cookie"))
            voter, cookie = self.voter(user)
            payload = arena.board_payload(voter, is_maintainer=arena.maintainer_id(user) is not None,
                                          lock_goals=bool(voter))
            return self.json(HTTPStatus.OK, payload, cookie)
        if path == "/api/profile":
            user = arena.user(self.headers.get("Cookie"))
            if not user:
                return self.json(HTTPStatus.UNAUTHORIZED, {"error": "Sign in to see your profile."})
            profile = arena.profile(user)
            return self.json(HTTPStatus.OK, profile)
        if path == "/api/access":
            cookie = self.headers.get("Cookie")
            return self.json(HTTPStatus.OK, arena.access(arena.user(cookie), cookie))
        if path == "/api/issue-detail":
            try:
                params = parse_qs(url.query, max_num_fields=3)
                source_id = params.get("id", [""])[0]
                page = int(params.get("page", ["1"])[0])
                return self.json(HTTPStatus.OK, arena.issue_detail.get(source_id, page=page, allow_stale=True))
            except KeyError:
                return self.json(HTTPStatus.NOT_FOUND, {"error": "This source is no longer a GitHub issue."})
            except ValueError as error:
                return self.json(HTTPStatus.BAD_REQUEST, {"error": str(error)})
            except OSError:
                return self.json(HTTPStatus.BAD_GATEWAY, {"error": "Couldn’t load the issue from GitHub. Try again."})
        if path == "/api/goals/revisions":
            try:
                params = parse_qs(url.query, max_num_fields=4)
                ids = params.get("id", [])
                if len(ids) != 1:
                    raise ValueError("Choose a goal to see its prompt history.")
                rows = board.revisions(ids[0])
            except KeyError:
                return self.json(HTTPStatus.NOT_FOUND, {"error": "This goal is no longer available."})
            except ValueError as error:
                return self.json(HTTPStatus.BAD_REQUEST, {"error": str(error)})
            return self.json(HTTPStatus.OK, {"revisions": [dict(row, brief=goal_brief(row, pinned=True)) for row in rows]})
        if path == "/healthz":
            return self.json(HTTPStatus.OK, {"ok": True})
        if path == "/api/frontier":
            return self.json(HTTPStatus.OK, arena.frontier_feed())
        if path == "/api/workers":
            user = arena.user(self.headers.get("Cookie"))
            reviewer_id = arena.maintainer_id(user)
            voter, new_cookie = self.voter(user)
            if not arena.hosted and arena.preview_writes and not new_cookie:
                reviewer_id = voter
            voter_id = user.id if user else (voter if not new_cookie else None)
            local_feed = arena.worker_feed(reviewer_id=reviewer_id, voter_id=voter_id)
            if parse_qs(url.query).get("scope") != ["legacy"]:
                return self.json(HTTPStatus.OK, arena.native_worker_feed(local_feed))
            return self.json(HTTPStatus.OK, arena.legacy_worker_feed(local_feed))
        if path == "/api/task-sources":
            try:
                params = parse_qs(url.query, max_num_fields=10)
            except ValueError:
                return self.json(HTTPStatus.BAD_REQUEST, {"error": "Enter a valid Physlib task search."})
            query = params.get("q", [""])[0].strip()
            kind = params.get("kind", [""])[0]
            offset = params.get("offset", ["0"])[0]
            subjects = set(params.get("subjects", [""])[0].split(",")) - {""}
            goal_types = set(params.get("goal_types", [""])[0].split(",")) - {""}
            if "important-results" in goal_types:
                goal_types.remove("important-results")
                goal_types.add("established-results")
            folders = set(params.get("folders", [""])[0].split(",")) - {""}
            if (len(query) > 200 or (kind and kind not in TASK_KINDS) or not re.fullmatch(r"[0-9]{1,8}", offset)
                    or not subjects.issubset(TASK_SUBJECTS) or not goal_types.issubset(TASK_GOAL_TYPES)
                    or not folders.issubset(TASK_FOLDERS)):
                return self.json(HTTPStatus.BAD_REQUEST, {"error": "Enter a valid Physlib task search."})
            try:
                feed = arena.search_tasks(query, kind, int(offset), subjects=subjects, goal_types=goal_types, folders=folders)
            except TaskCatalogUnavailable as error:
                return self.json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": str(error)})
            user = arena.user(self.headers.get("Cookie"))
            voter, cookie = self.voter(user)
            return self.json(HTTPStatus.OK, arena.score_tasks(feed, voter), cookie)
        if path == "/api/issues":
            return self.json(HTTPStatus.OK, arena.issue_feed())
        match = re.fullmatch(r"/briefs/([a-zA-Z0-9_-]+)\.txt", path)
        if match:
            try:
                params = parse_qs(url.query, keep_blank_values=True, max_num_fields=4)
            except ValueError:
                return self.json(HTTPStatus.BAD_REQUEST, {"error": "Invalid brief query."})
            revisions = params.get("revision")
            view = params.get("view")
            checkpoint = params.get("checkpoint")
            if view is not None and (view not in (["draft"], ["roadmap"]) or revisions is None):
                return self.json(HTTPStatus.BAD_REQUEST, {"error": "Choose a saved revision and drafting view."})
            if checkpoint is not None and (revisions is None or view is not None or len(checkpoint) != 1
                                           or not re.fullmatch(r"[1-9][0-9]{0,8}", checkpoint[0])):
                return self.json(HTTPStatus.BAD_REQUEST, {"error": "Choose a saved revision and numbered checkpoint."})
            if revisions is not None:
                if len(revisions) != 1 or not re.fullmatch(r"[1-9][0-9]{0,18}", revisions[0]):
                    return self.json(HTTPStatus.BAD_REQUEST, {"error": "Choose a valid goal revision."})
                try:
                    saved = board.saved_revision(match[1], int(revisions[0]))
                except ValueError as error:
                    return self.json(HTTPStatus.BAD_REQUEST, {"error": str(error)})
                if saved is None:
                    return self.json(HTTPStatus.NOT_FOUND, {"error": "Goal revision not found."})
                if view is not None:
                    feedback = board.roadmap_feedback(saved["id"], saved["revision"])
                    plan = roadmap_brief(saved, feedback, draft_prompt=view == ["draft"])
                    return self.respond(HTTPStatus.OK, "text/plain", plan.encode())
                try:
                    step = select_checkpoint(saved, int(checkpoint[0])) if checkpoint is not None else None
                except WorkerError as error:
                    return self.json(HTTPStatus.NOT_FOUND, {"error": str(error)})
                brief = goal_brief(saved, pinned=True, checkpoint=step)
                return self.respond(HTTPStatus.OK, "text/plain", brief.encode())
            goal = next((row for row in board.get(hosted=arena.hosted)["goals"] if row["id"] == match[1]), None)
            if goal:
                if goal["approval_required"]:
                    try:
                        goal = board.dispatchable_goal(goal["id"], hosted=arena.hosted)
                    except GoalConflict as error:
                        return self.json(HTTPStatus.CONFLICT, {"error": str(error)})
                    except ValueError as error:
                        return self.json(HTTPStatus.BAD_REQUEST, {"error": str(error)})
                issue = arena.brief_issue(goal.get("source_id"))
                return self.respond(HTTPStatus.OK, "text/plain", goal_brief(goal, issue).encode())
        self.json(HTTPStatus.NOT_FOUND, {"error": "Page not found."})

    def do_HEAD(self):
        self.do_GET()

    def read_json(self, limit=16_384):
        if self.headers.get_content_type() != "application/json":
            raise ValueError("Use a JSON request.")
        length = int(self.headers.get("Content-Length", "0"))
        if not 0 < length <= limit:
            raise ValueError("Invalid request size.")
        payload = json.loads(self.rfile.read(length))
        if not isinstance(payload, dict):
            raise ValueError("Invalid request.")
        return payload

    def bearer_token(self):
        scheme, _, token = self.headers.get("Authorization", "").partition(" ")
        return token if scheme.lower() == "bearer" and token else None

    def do_POST(self):
        arena = self.runtime
        board = arena.board
        auth = arena.auth
        path = urlsplit(self.path).path
        if path not in {"/auth/github/logout", "/api/vote", "/api/source-vote", "/api/source-goal", "/api/goals", "/api/goals/edit", "/api/goals/queue",
                        "/api/goals/submit-for-review", "/api/goals/draft", "/api/goals/edit-proposal", "/api/directions",
                        "/api/goals/draft-invite", "/api/goals/draft-agent", "/api/goals/return-to-proposal",
                        "/api/directions/edit", "/api/directions/delete", "/api/workers/review", "/api/workers/evidence-vote",
                        "/api/workers/invite", "/api/workers/report", "/api/issue-claims/invite",
                        "/api/issue-claims", "/api/issue-claims/release", "/api/issue-write", "/api/profile"}:
            return self.json(HTTPStatus.NOT_FOUND, {"error": "Page not found."})
        if self.headers.get("Sec-Fetch-Site") == "cross-site":
            return self.json(HTTPStatus.FORBIDDEN, {"error": "Open the goal board to make changes."})
        if arena.public_read_only:
            if self.headers.get("Origin") != arena.public_origin:
                return self.json(HTTPStatus.FORBIDDEN, {"error": "Open the Arena to make changes."})
            return self.json(HTTPStatus.FORBIDDEN, {"error": "This Arena is read-only."})

        # The portable client authenticates with tickets or worker credentials.
        # Browser writes below also require an allowed Origin and session.
        if path == "/api/goals/draft-agent":
            try:
                token = self.bearer_token()
                if token is None:
                    raise DraftTicketError("An Arena draft ticket is required.", HTTPStatus.UNAUTHORIZED)
                payload = self.read_json(limit=MAX_TICKET_JSON_BYTES)
                result = arena.draft_agent(token, payload)
                return self.json(HTTPStatus.OK, result)
            except DraftTicketError as error:
                return self.json(error.status, {"error": str(error)})
            except KeyError:
                return self.json(HTTPStatus.NOT_FOUND, {"error": "This proposal is no longer available."})
            except GoalConflict as error:
                return self.json(HTTPStatus.CONFLICT, {"error": str(error)})
            except ValueError as error:
                return self.json(HTTPStatus.BAD_REQUEST, {"error": str(error)})
        if path == "/api/workers/report":
            try:
                token = self.bearer_token()
                if token is None:
                    return self.json(HTTPStatus.UNAUTHORIZED, {"error": "A worker credential is required."})
                payload = self.read_json()
                result = arena.report_worker(token, payload)
                return self.json(HTTPStatus.OK, result)
            except WorkerError as error:
                return self.json(error.status, {"error": str(error)})
            except KeyError:
                return self.json(HTTPStatus.NOT_FOUND, {"error": "This task is no longer available."})
            except GoalConflict as error:
                return self.json(HTTPStatus.CONFLICT, {"error": str(error)})
            except ValueError as error:
                return self.json(HTTPStatus.BAD_REQUEST, {"error": str(error)})
        if path in {"/api/issue-claims", "/api/issue-claims/release"}:
            try:
                token = self.bearer_token()
                if token is None:
                    return self.json(HTTPStatus.UNAUTHORIZED, {"error": "An Arena claim ticket is required."})
                payload = self.read_json()
                if path == "/api/issue-claims":
                    return self.json(HTTPStatus.OK, arena.claim_issue(token, payload))
                if payload:
                    raise ValueError("Send an empty JSON object to release the issue.")
                return self.json(HTTPStatus.OK, arena.issue_claims.release(token))
            except IssueClaimError as error:
                return self.json(error.status, {"error": str(error)})
            except ValueError as error:
                return self.json(HTTPStatus.BAD_REQUEST, {"error": str(error)})
        if arena.public_origin and self.headers.get("Origin") != arena.public_origin:
            return self.json(HTTPStatus.FORBIDDEN, {"error": "Open the Arena to make changes."})
        if arena.sign_in_required and auth is None:
            return self.json(HTTPStatus.UNAUTHORIZED, {"error": "Sign in with GitHub to make changes."})
        if path == "/auth/github/logout":
            cookie = auth.logout(self.headers.get("Cookie")) if auth else None
            return self.json(HTTPStatus.OK, {"ok": True}, session_cookie=cookie)
        user = arena.user(self.headers.get("Cookie"))
        if auth and not user:
            return self.json(HTTPStatus.UNAUTHORIZED, {"error": "Sign in with GitHub to make changes."})
        if path == "/api/issue-write":
            if not auth or not auth.can_write_issues:
                return self.json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "GitHub issue writes are not configured for this Arena."})
            token = auth.issue_token(self.headers.get("Cookie"))
            if not token:
                return self.json(HTTPStatus.FORBIDDEN, {"error": "Sign in again to write to GitHub."})
            try:
                payload = self.read_json(limit=1_048_576)
                result = arena.write_upstream_issue(payload, token)
                return self.json(HTTPStatus.OK, result)
            except IssueWriteError as error:
                return self.json(error.status, {"error": str(error)})
            except ValueError as error:
                return self.json(HTTPStatus.BAD_REQUEST, {"error": str(error)})
        if path == "/api/profile":
            if not user:
                return self.json(HTTPStatus.UNAUTHORIZED, {"error": "Sign in to edit your profile."})
            try:
                return self.json(HTTPStatus.OK, {"details": save_profile_details(board, user, self.read_json())})
            except ValueError as error:
                return self.json(HTTPStatus.BAD_REQUEST, {"error": str(error)})
        voter, cookie = self.voter(user)
        maintainer_id = arena.maintainer_id(user)
        if path == "/api/workers/evidence-vote":
            voter_id = user.id if user else voter
            try:
                reviewer_id = maintainer_id or (voter if not arena.hosted else None)
                feed = arena.vote_evidence(self.read_json(), voter_id=voter_id, reviewer_id=reviewer_id)
                return self.json(HTTPStatus.OK, feed, cookie)
            except WorkerError as error:
                return self.json(error.status, {"error": str(error)}, cookie)
            except ValueError as error:
                return self.json(HTTPStatus.BAD_REQUEST, {"error": str(error)}, cookie)
        if path == "/api/workers/review":
            local_review = not arena.hosted and arena.preview_writes
            reviewer_id = voter if local_review else maintainer_id
            if reviewer_id is None:
                return self.json(HTTPStatus.FORBIDDEN, {"error": "A verified Arena maintainer must review the result."})
            try:
                payload = self.read_json()
                arena.review_result(payload, reviewer_id=reviewer_id, reviewer_login=user.login if user else "",
                                    checkpoint_only=local_review)
                feed = arena.worker_feed(reviewer_id=reviewer_id, voter_id=user.id if user else voter)
                return self.json(HTTPStatus.OK, feed, cookie)
            except WorkerError as error:
                return self.json(error.status, {"error": str(error)})
            except GoalConflict as error:
                return self.json(HTTPStatus.CONFLICT, {"error": str(error)})
            except KeyError:
                return self.json(HTTPStatus.NOT_FOUND, {"error": "This ticket is unavailable."})
            except ValueError as error:
                return self.json(HTTPStatus.BAD_REQUEST, {"error": str(error)})
        if path == "/api/issue-claims/invite":
            try:
                return self.json(HTTPStatus.CREATED, arena.issue_claims.invite(voter, self.read_json()), cookie)
            except IssueClaimError as error:
                return self.json(error.status, {"error": str(error)}, cookie)
            except ValueError as error:
                return self.json(HTTPStatus.BAD_REQUEST, {"error": str(error)}, cookie)
        if path == "/api/workers/invite":
            try:
                payload = self.read_json()
                invite = arena.invite_worker(payload, user=user, voter=voter)
                return self.json(HTTPStatus.CREATED, invite, cookie)
            except WorkerError as error:
                return self.json(error.status, {"error": str(error)})
            except KeyError:
                return self.json(HTTPStatus.NOT_FOUND, {"error": "This task is no longer available."})
            except GoalConflict as error:
                return self.json(HTTPStatus.CONFLICT, {"error": str(error)})
            except ValueError as error:
                return self.json(HTTPStatus.BAD_REQUEST, {"error": str(error)})
        created = None
        try:
            ticket_change = path in {"/api/goals", "/api/goals/edit", "/api/goals/draft"}
            request_limit = MAX_TICKET_JSON_BYTES if ticket_change else 32_768 if path == "/api/goals/edit-proposal" else 16_384
            payload = self.read_json(limit=request_limit)
            if ticket_change and "roadmap" in payload and not isinstance(payload["roadmap"], str):
                raise ValueError("Roadmap must be text.")
            editor_login = user.login if user else None
            if path == "/api/source-vote":
                task = arena.official_task(payload.get("id"))
                return self.json(HTTPStatus.OK, board.source_vote(voter, task["id"], payload.get("value"),
                                                                  voter_login=editor_login), cookie)
            elif path == "/api/source-goal":
                created = arena.propose_source_goal(voter, payload.get("id"))
            elif path == "/api/vote":
                if "value" in payload:
                    value = payload["value"]
                    if type(value) is not int:
                        raise ValueError("Choose an upvote, downvote, or no vote.")
                else:
                    value = payload.get("voted")
                    if type(value) is not bool:
                        raise ValueError("Choose an upvote, downvote, or no vote.")
                board.vote(voter, payload.get("kind"), payload.get("id"), value, voter_login=editor_login)
            elif path == "/api/goals":
                issue = None
                source = None
                number = payload.get("issue_number")
                source_id = payload.get("source_id")
                if source_id is not None:
                    source, issue = task_record_links(arena.official_task(source_id))
                elif number is not None:
                    issue = arena.issue_link(number)
                created = board.propose(voter, payload.get("title"), payload.get("category"),
                                        payload.get("description"), payload.get("evidence", ""), issue=issue,
                                        source=source, queued=payload.get("queued", False),
                                        author_login=editor_login, roadmap=payload.get("roadmap", ""),
                                        goal_type=payload.get("goal_type"), hosted=arena.hosted)
            elif path == "/api/goals/submit-for-review":
                board.submit_goal_for_review(voter, payload.get("id"), payload.get("revision"), hosted=arena.hosted)
            elif path == "/api/goals/draft-invite":
                invite = board.invite_draft(payload.get("id"), payload.get("revision"), volunteer_login=editor_login)
                return self.json(HTTPStatus.CREATED, invite, cookie)
            elif path == "/api/goals/draft":
                board.draft_proposal(voter, payload.get("id"), payload.get("revision"),
                                     payload.get("description"), payload.get("roadmap"), editor_login=editor_login)
            elif path == "/api/goals/edit-proposal":
                classification = {key: payload[key] for key in ("category", "goal_type") if key in payload}
                board.edit_proposal(voter, payload.get("id"), payload.get("revision"),
                                    payload.get("title"), payload.get("description"), editor_login=editor_login,
                                    hosted=arena.hosted, **classification)
            elif path == "/api/goals/return-to-proposal":
                board.return_to_proposal(voter, payload.get("id"), payload.get("revision"),
                                         editor_login=editor_login, hosted=arena.hosted)
            elif path == "/api/goals/queue":
                arena.set_goal_queued(voter, payload, editor_login=editor_login, maintainer_id=maintainer_id)
            elif path == "/api/goals/edit":
                arena.edit_goal(voter, payload, editor_login=editor_login, is_maintainer=maintainer_id is not None)
            elif path == "/api/directions/delete":
                if cookie is not None:
                    raise PermissionError("Use the browser that posted this comment to delete it.")
                board.delete_direction(voter, payload.get("id"))
            elif path == "/api/directions/edit":
                if cookie is not None:
                    raise PermissionError("Use the browser that posted this comment to edit it.")
                board.edit_direction(voter, payload.get("id"), payload.get("text"))
            else:
                created = board.add_direction(voter, payload.get("goal_id"), payload.get("text"),
                                              author_login=user.login if user else None,
                                              question_revision=payload.get("question_revision"),
                                              kind=payload.get("kind", "discussion"), reply_to=payload.get("reply_to"))
        except PermissionError as error:
            return self.json(HTTPStatus.FORBIDDEN, {"error": str(error)})
        except TaskCatalogUnavailable as error:
            return self.json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": str(error)}, cookie)
        except SourceVoteMoved as error:
            return self.json(HTTPStatus.CONFLICT, {"error": str(error), "goal_id": error.goal_id}, cookie)
        except GoalConflict as error:
            return self.json(HTTPStatus.CONFLICT, {"error": str(error)}, cookie)
        except ValueError as error:
            return self.json(HTTPStatus.BAD_REQUEST, {"error": str(error)}, cookie)
        except KeyError:
            return self.json(HTTPStatus.NOT_FOUND, {"error": "This goal or direction is no longer available."}, cookie)
        payload = arena.board_payload(voter, created, is_maintainer=maintainer_id is not None)
        self.json(HTTPStatus.OK, payload, cookie)


def make_handler(board, _legacy_activity=None, *, frontend_dir=None, workers=None, cookie_path="/", cookie_name="oracle_voter",
                 auth=None, public_origin=None, issues=None, task_sources=None, github_sources=None,
                 issue_detail=None, preview_writes=True, maintainer_ids=(), frontier_library=None,
                 issue_claims=None, issue_writer=None, frontier_changes=None):
    """Bind one runtime and its HTTP settings to a request-handler class."""
    arena = ArenaRuntime(
        board, workers=workers, auth=auth, public_origin=public_origin, preview_writes=preview_writes,
        maintainer_ids=maintainer_ids, issues=issues, task_sources=task_sources, github_sources=github_sources,
        issue_detail=issue_detail, issue_claims=issue_claims, issue_writer=issue_writer,
        frontier_library=frontier_library, frontier_changes=frontier_changes,
    )
    assets_dir = frontend_dir

    class Handler(ArenaHandler):
        runtime = arena
        frontend_dir = assets_dir
        voter_cookie_path = cookie_path
        voter_cookie_name = cookie_name

    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8876)
    parser.add_argument("--database", type=Path, default=ROOT / ".local" / "board.sqlite3")
    bundled_frontend = ROOT / "public"
    parser.add_argument(
        "--frontend-dir", type=Path,
        default=bundled_frontend if (bundled_frontend / "index.html").is_file() else None,
        help="Serve the PhyslibArena public/ directory. Defaults to the frontend bundled with a prepared release.",
    )
    parser.add_argument("--public-origin")
    parser.add_argument("--frontier-library", metavar="OWNER/REPOSITORY:LEAN/PATH",
                        help="Show commits at this path in a public Frontier library.")
    parser.add_argument("--frontier-core", metavar="gerrit:URL|github:OWNER/REPOSITORY",
                        help="Read Frontier changes and review votes from this Core server.")
    parser.add_argument("--frontier-core-public-url",
                        help="The Core server's address as agents and readers reach it, if it differs.")
    parser.add_argument("--public-read-only", action="store_true", help="Serve public Arena views without GitHub sign-in or writes.")
    parser.add_argument("--preview-sign-in", action="store_true",
                        help="Local preview only: sign in as a test contributor or maintainer instead of with GitHub.")
    parser.add_argument("--cookie-path", default="/")
    parser.add_argument("--github-client-id-file", type=Path)
    parser.add_argument("--github-client-secret-file", type=Path)
    parser.add_argument("--github-issue-writes", action="store_true", help="Use a GitHub App user session for issue writes.")
    parser.add_argument("--maintainer-github-id", action="append", default=[], metavar="ID",
                        help="Allow this GitHub account to approve native goals. Repeat for additional maintainers.")
    args = parser.parse_args()
    if args.frontend_dir is not None and not (args.frontend_dir / "index.html").is_file():
        parser.error("--frontend-dir must point to the PhyslibArena public/ directory containing index.html.")
    auth_options = (args.public_origin, args.github_client_id_file, args.github_client_secret_file)
    if args.preview_sign_in:
        if any(auth_options) or args.public_read_only or args.github_issue_writes or args.maintainer_github_id:
            parser.error("--preview-sign-in is for a local preview and cannot be combined with public or GitHub options.")
    if args.public_read_only:
        if not args.public_origin:
            parser.error("--public-read-only requires --public-origin.")
        if args.github_client_id_file or args.github_client_secret_file or args.github_issue_writes:
            parser.error("--public-read-only cannot be used with GitHub authentication options.")
    elif any(auth_options) and not all(auth_options):
        parser.error("Provide --public-origin, --github-client-id-file and --github-client-secret-file for public use.")
    if args.github_issue_writes and not args.public_origin:
        parser.error("GitHub issue writes require the GitHub App sign-in configuration.")
    if args.maintainer_github_id and (args.public_read_only or not all(auth_options)):
        parser.error("--maintainer-github-id requires GitHub sign-in.")
    if any(not GITHUB_ACCOUNT_ID.fullmatch(value) for value in args.maintainer_github_id):
        parser.error("--maintainer-github-id must be a numeric GitHub account ID.")
    args.database.parent.mkdir(parents=True, exist_ok=True)
    auth = None
    if args.preview_sign_in:
        auth = PreviewAuth(args.cookie_path)
        args.public_origin = f"http://127.0.0.1:{args.port}"
        args.maintainer_github_id = list(MAINTAINER_IDS)
    elif args.public_origin and not args.public_read_only:
        try:
            auth = GithubAuth(args.database.with_name("github-auth.sqlite3"), args.github_client_id_file.read_text().strip(),
                              args.github_client_secret_file.read_text().strip(), args.public_origin, args.cookie_path,
                              issue_writes=args.github_issue_writes)
        except (OSError, ValueError) as error:
            parser.error(str(error))
    frontier_changes = None
    if args.frontier_core:
        try:
            options = {"public_url": args.frontier_core_public_url} if args.frontier_core_public_url else {}
            frontier_changes = FrontierChanges(open_core(args.frontier_core, **options))
        except (TypeError, ValueError) as error:
            parser.error(str(error))
    try:
        handler = make_handler(
            Board(args.database),
            frontend_dir=args.frontend_dir, auth=auth, public_origin=args.public_origin, cookie_path=args.cookie_path,
            preview_writes=not args.public_read_only, maintainer_ids=args.maintainer_github_id,
            frontier_library=FrontierLibrary(args.frontier_library) if args.frontier_library else None,
            frontier_changes=frontier_changes,
        )
    except ValueError as error:
        parser.error(str(error))
    with ThreadingHTTPServer(("127.0.0.1", args.port), handler) as server:
        print(f"Physlib Arena at http://127.0.0.1:{server.server_port}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
