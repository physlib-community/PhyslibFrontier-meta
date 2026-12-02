"""Serve Physlib Arena's data API and an optional local frontend checkout."""
import argparse
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from http import HTTPStatus
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
from threading import Lock, Thread
from time import monotonic
from urllib.parse import parse_qs, unquote, urlsplit
import uuid

from activity import ActivityFeed
from arena_issues import ISSUE_PATH, IssuesFeed
from board import Board, GoalConflict, MAX_ROADMAP_CHARS, SourceVoteMoved
from github_auth import AuthError, GithubAuth, ProviderError
from github_issue_detail import GithubIssueDetail
from github_issue_sources import GithubIssueSources, most_recent_assignment
from github_issue_writes import IssueWriteError, issue_description, write_issue
from github_support import load_snapshot, read_github_json, timestamp
from issue_claims import IssueClaimError, IssueClaims
from task_sources import TASK_FOLDERS, TASK_GOAL_TYPES, TASK_KINDS, TASK_SUBJECTS, TaskSources
from timeline import TimelineFeed
from workers import WorkerError, Workers

ROOT = Path(__file__).resolve().parent
STATIC = {
    "/": ("index.html", "text/html"),
    "/about-arena-build.png": ("about-arena-build.png", "image/png"),
    "/about-ecosystem.png": ("about-ecosystem.png", "image/png"),
    "/roadmap-light.webp": ("roadmap-light.webp", "image/webp"),
    "/roadmap-dark.webp": ("roadmap-dark.webp", "image/webp"),
    "/preview-roadmaps.js": ("preview-roadmaps.js", "text/javascript"),
    "/app.js": ("app.js", "text/javascript"),
    "/agent-choice.js": ("agent-choice.js", "text/javascript"),
    "/agent-guide.txt": ("agent-guide.txt", "text/plain"),
    "/globe.js": ("globe.js", "text/javascript"),
    "/goal-demo.js": ("goal-demo.js", "text/javascript"),
    "/goal-demo-actions.js": ("goal-demo-actions.js", "text/javascript"),
    "/goal-workflow.js": ("goal-workflow.js", "text/javascript"),
    "/goal-workflow.css": ("goal-workflow.css", "text/css"),
    "/examples/wilson-line.lean": ("examples/wilson-line.lean", "text/plain"),
    "/ticket-results.js": ("ticket-results.js", "text/javascript"),
    "/ticket-discussion.js": ("ticket-discussion.js", "text/javascript"),
    "/ticket-reader.js": ("ticket-reader.js", "text/javascript"),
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
PHYS_LIB = "https://github.com/leanprover-community/physlib"
PHYS_LIB_REPOSITORY = PHYS_LIB.removeprefix("https://github.com/")
PR_ADDITION_REQUESTS = 3
PR_ADDITION_WINDOW = 600
PR_ADDITION_RETRY = 120
PR_ADDITION_CACHE_LIMIT = 128
# JSON can encode one non-BMP character as two six-byte escapes. The previous
# ticket limit covers the prompt, acceptance criteria and other fields.
MAX_TICKET_JSON_BYTES = 12 * MAX_ROADMAP_CHARS + 96 * 1024
GITHUB_ACCOUNT_ID = re.compile(r"[1-9][0-9]{0,19}")


class TaskCatalogUnavailable(ValueError):
    pass


def task_record_links(task):
    source = (task["id"], task["source"], task["url"])
    matched = ISSUE_PATH.fullmatch(task["url"])
    issue = (int(matched[1]), *source[1:]) if matched and task["id"] == f"issue-{matched[1]}" else None
    return source, issue


def goal_brief(goal, issue=None):
    prompt = (issue or {}).get("agent_prompt") or goal["description"]
    lines = [
        goal["title"],
        f"{goal['category']} · Revision {goal['revision']}",
        "",
        "Agent prompt",
        prompt or "Scope still to be drafted.",
        "",
        "What to check",
        goal["evidence"] or "Checks still to be drafted.",
    ]
    if goal.get("roadmap"):
        lines.extend(["", "Draft roadmap", goal["roadmap"]])
    if goal["source"]:
        lines.extend(["", f"{goal['source']['label']}: {goal['source']['url']}"])
    if issue:
        lines.extend(["", "GitHub issue", issue["title"], issue["url"], "",
                      issue_description(issue["body"]) or "This issue has no description."])
    if issue or goal.get("issue_number"):
        lines.extend(["", "Read the current GitHub issue and discussion before starting. Use their current scope if this brief is out of date."])
    return "\n".join(lines) + "\n"


def board_payload(board, voter, created=None, *, goal_locked=None, hosted=False, is_maintainer=False):
    payload = board.get(voter, goal_locked=goal_locked, hosted=hosted, is_maintainer=is_maintainer)
    for goal in payload["goals"]:
        goal["brief"] = goal_brief(goal)
    if created:
        payload["created"] = created
    return payload


def load_pr_additions(path):
    snapshot = load_snapshot(path)
    if not isinstance(snapshot, dict) or snapshot.get("repository") != PHYS_LIB_REPOSITORY:
        return {}
    rows = snapshot.get("pull_requests")
    if not isinstance(rows, list):
        return {}
    counts = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        number, additions = row.get("number"), row.get("additions")
        updated_at = timestamp(row.get("updatedAt"))
        if type(number) is int and number > 0 and type(additions) is int and additions >= 0 and updated_at is not None:
            counts[number] = additions, updated_at
    return counts


def load_contributor_totals(path):
    snapshot = load_snapshot(path)
    if not isinstance(snapshot, dict) or snapshot.get("repository") != PHYS_LIB_REPOSITORY:
        return {"contributor_totals": {}, "contributor_totals_through": None}
    through = snapshot.get("through")
    contributors = snapshot.get("contributors")
    if timestamp(through) is None or not isinstance(contributors, dict):
        return {"contributor_totals": {}, "contributor_totals_through": None}
    return {"contributor_totals": contributors, "contributor_totals_through": through}


def tracked_pr_number(row):
    number = row.get("number")
    return number if type(number) is int and number > 0 and row.get("url") == f"{PHYS_LIB}/pull/{number}" else None


def with_pr_additions(feed, fields, counts):
    if not counts:
        return feed

    def decorate(row):
        measurement = counts.get(tracked_pr_number(row))
        if measurement is None:
            return row
        additions, measured_at = measurement
        observed_at = timestamp(row.get("date"))
        if ((observed_at is None and row.get("state") in ("open", "draft")) or
            (observed_at is not None and observed_at > measured_at)):
            return dict(row, additions=additions, additions_estimated=True)
        return dict(row, additions=additions)

    return {**feed, **{field: [decorate(row) for row in feed[field]] for field in fields}}


def fetch_pr_additions(number):
    try:
        row, _ = read_github_json(f"https://api.github.com/repos/{PHYS_LIB_REPOSITORY}/pulls/{number}", "PhyslibArena-LOC")
    except (OSError, ValueError):
        return None
    if not isinstance(row, dict) or row.get("number") != number or row.get("html_url") != f"{PHYS_LIB}/pull/{number}":
        return None
    additions, updated_at = row.get("additions"), timestamp(row.get("updated_at"))
    return (additions, updated_at) if type(additions) is int and additions >= 0 and updated_at is not None else None


class LivePRAdditions:
    def __init__(self, seed, fetch=fetch_pr_additions, clock=monotonic):
        self._seed = seed
        self._fetch = fetch
        self._clock = clock
        self._live = {}
        self._attempts = deque()
        self._lock = Lock()
        self._busy = False

    def _refresh(self, numbers):
        try:
            with ThreadPoolExecutor(max_workers=PR_ADDITION_REQUESTS) as pool:
                for number, measurement in zip(numbers, pool.map(self._fetch, numbers)):
                    if measurement is None:
                        continue
                    with self._lock:
                        previous = self._live.get(number, self._seed.get(number))
                        if previous is None or measurement[1] >= previous[1]:
                            self._live.pop(number, None)
                            self._live[number] = measurement
                            if len(self._live) > PR_ADDITION_CACHE_LIMIT:
                                self._live.pop(next(iter(self._live)))
        finally:
            with self._lock:
                self._busy = False

    def activity(self, feed):
        with self._lock:
            counts = {**self._seed, **self._live}
            now = self._clock()
            while self._attempts and now - self._attempts[0][0] >= PR_ADDITION_WINDOW:
                self._attempts.popleft()
            available = PR_ADDITION_REQUESTS - len(self._attempts)
            if available and not self._busy:
                attempted = {number for when, number in self._attempts if now - when < PR_ADDITION_RETRY}
                candidates = {}
                for row in feed["items"]:
                    number, observed = tracked_pr_number(row), timestamp(row.get("date"))
                    if number is None or number in attempted or observed is None or row.get("state") not in ("open", "draft", "merged"):
                        continue
                    if number not in counts or observed > counts[number][1]:
                        candidates[number] = observed
                numbers = sorted(candidates, key=candidates.get, reverse=True)[:available]
                if numbers:
                    self._attempts.extend((now, number) for number in numbers)
                    self._busy = True
                    Thread(target=self._refresh, args=(numbers,), daemon=True).start()
            refreshing = self._busy
        return dict(with_pr_additions(feed, ("items", "linked"), counts), additions_refreshing=refreshing)

    def timeline(self, feed):
        with self._lock:
            counts = {**self._seed, **self._live}
        return with_pr_additions(feed, ("events",), counts)


def make_handler(board, activity, *, frontend_dir=None, timeline=None, workers=None, cookie_path="/", cookie_name="oracle_voter",
                 auth=None, public_origin=None, issues=None, task_sources=None, github_sources=None,
                 issue_detail=None, preview_writes=True, maintainer_ids=()):
    public_read_only = bool(public_origin and auth is None and not preview_writes)
    hosted = auth is not None
    maintainer_ids = frozenset(maintainer_ids)
    if any(not isinstance(value, str) or not GITHUB_ACCOUNT_ID.fullmatch(value) for value in maintainer_ids):
        raise ValueError("Use numeric GitHub account IDs for Arena maintainers.")
    if maintainer_ids and not hosted:
        raise ValueError("Arena maintainer accounts require GitHub sign-in.")
    if public_origin and auth is None and not public_read_only:
        raise ValueError("GitHub sign-in is required for a public Arena.")
    if public_read_only:
        origin = urlsplit(public_origin)
        if origin.scheme != "https" or not origin.hostname or public_origin != f"https://{origin.netloc}" or origin.username is not None:
            raise ValueError("A public read-only Arena requires an HTTPS public origin.")
    sign_in_required = auth is not None or not preview_writes
    timeline = timeline or TimelineFeed(cache_path=board.database.with_name("timeline-cache.json"))
    workers = workers or Workers(board.database.with_name(board.database.stem + "-workers.sqlite3"))
    issues = issues or IssuesFeed(cache_path=board.database.with_name("issues-cache.json"))
    task_sources = task_sources or TaskSources(board.database.with_name("task-sources-cache.json"))
    issue_detail = issue_detail or GithubIssueDetail()
    github_sources = github_sources or GithubIssueSources(board.database.with_name("issue-sources-cache.json"))
    issue_claims = IssueClaims(board.database.with_name(board.database.stem + "-issue-claims.sqlite3"))
    pr_additions = LivePRAdditions(load_pr_additions(ROOT / "pr-additions.json"))
    contributor_totals = load_contributor_totals(ROOT / "contributor-additions.json")
    assignment_lock = Lock()

    def goal_locks():
        assignments = workers.get()["workers"]
        active = {worker["goal_id"] for worker in assignments if worker["online"]}
        review = {(worker["goal_id"], worker["revision"]) for worker in assignments
                  if worker["status"] == "evidence-ready" and
                  (not worker["reviews"] or worker["reviews"][-1]["decision"] == "accept")}
        return lambda goal_id, revision: goal_id in active or (goal_id, revision) in review

    def dispatchable_goal(goal_id, revision=None, *, require_revision=False):
        goal = board.dispatchable_goal(goal_id, revision, hosted=hosted, require_revision=require_revision)
        source_id = goal.get("source_id")
        issue = None
        if source_id and re.fullmatch(r"(?:website-)?issue-[1-9][0-9]{0,8}", source_id):
            try:
                detail = issue_detail.get(source_id)
            except (OSError, ValueError, KeyError) as error:
                raise WorkerError("Couldn’t verify the GitHub issue. Try again before claiming it.", 503) from error
            issue = detail["issue"]
            closing_pr = any(pr.get("will_close") and pr.get("state") in ("OPEN", "MERGED")
                             for pr in detail.get("pull_requests", []))
            if issue.get("state") != "open" or issue.get("assignees") or closing_pr:
                raise GoalConflict("This issue is already assigned, in review, or closed on GitHub.")
        return goal, issue

    def validate_pairing(goal_id, revision, approved_at):
        if revision is None and not hosted:
            return
        goal, _ = dispatchable_goal(goal_id, revision, require_revision=True)
        approval = goal["approval"]
        if approval and approved_at != approval["approved_at"]:
            raise GoalConflict("This invitation predates maintainer approval. Copy a new brief before claiming.")

    class Handler(BaseHTTPRequestHandler):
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
                flags = "; Secure" if public_origin else ""
                self.send_header("Set-Cookie", f"{cookie_name}={cookie}; Path={cookie_path}; HttpOnly; SameSite=Strict; Max-Age=31536000{flags}")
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
            for cookie in cookies:
                self.send_header("Set-Cookie", cookie)
            self.end_headers()

        def oauth(self, path, query):
            if auth is None:
                return self.json(HTTPStatus.NOT_FOUND, {"error": "GitHub sign-in is not configured for this preview."})
            if self.command != "GET":
                return self.json(HTTPStatus.METHOD_NOT_ALLOWED, {"error": "Open this sign-in link in your browser."})
            try:
                params = parse_qs(query, max_num_fields=10)
            except ValueError:
                return self.json(HTTPStatus.BAD_REQUEST, {"error": "Invalid sign-in link."})
            if path == "/auth/github/start":
                if self.headers.get("Sec-Fetch-Site") == "cross-site":
                    return self.json(HTTPStatus.FORBIDDEN, {"error": "Open the Arena to sign in."})
                return self.redirect(*auth.start(params.get("return", [""])[0]))
            state = params.get("state", [])
            code = params.get("code", [])
            try:
                if len(state) != 1 or len(code) != 1:
                    raise AuthError("GitHub sign-in did not complete. Please try again.")
                location, session = auth.complete(self.headers.get("Cookie"), state[0], code[0])
            except ProviderError as error:
                return self.json(HTTPStatus.BAD_GATEWAY, {"error": str(error)}, session_cookie=auth.clear_flow_cookie())
            except AuthError as error:
                return self.json(HTTPStatus.BAD_REQUEST, {"error": str(error)}, session_cookie=auth.clear_flow_cookie())
            return self.redirect(location, session, auth.clear_flow_cookie())

        def voter(self, user=None):
            if sign_in_required:
                return (user.voter if user else None), None
            try:
                cookie = SimpleCookie(self.headers.get("Cookie", ""))
                token = cookie.get(cookie_name)
                if token and re.fullmatch(r"[a-f0-9]{32}", token.value):
                    return token.value, None
            except CookieError:
                pass
            token = uuid.uuid4().hex
            return token, token

        def do_GET(self):
            url = urlsplit(self.path)
            path = unquote(url.path)
            if path in {"/auth/github/start", "/auth/github/callback"}:
                return self.oauth(path, url.query)
            if frontend_dir is not None and path in STATIC:
                name, mime_type = STATIC[path]
                asset = frontend_dir / name
                if asset.is_file():
                    body = asset.read_bytes()
                    tag = f'"{sha256(body).hexdigest()}"' if path != "/" else None
                    return self.respond(HTTPStatus.OK, mime_type, body, asset_tag=tag)
            if path == "/api/question-activity":
                return self.json(HTTPStatus.OK, board.question_activity())
            if path == "/api/activity":
                refresh = parse_qs(url.query).get("refresh") == ["1"]
                feed = pr_additions.activity(activity.get(refresh=refresh))
                return self.json(HTTPStatus.OK, {**feed, **contributor_totals})
            if path == "/api/board":
                user = auth.user(self.headers.get("Cookie")) if auth else None
                voter, cookie = self.voter(user)
                payload = board_payload(board, voter, goal_locked=goal_locks() if voter else None,
                                        hosted=hosted, is_maintainer=bool(user and user.id in maintainer_ids))
                return self.json(HTTPStatus.OK, payload, cookie)
            if path == "/api/access":
                user = auth.user(self.headers.get("Cookie")) if auth else None
                return self.json(HTTPStatus.OK, {
                    "required": sign_in_required,
                    "allowed": not sign_in_required or user is not None,
                    "user": {"login": user.login} if user else None,
                    "sign_in": "auth/github/start" if auth or preview_writes else None,
                    "sign_out": "auth/github/logout" if auth or preview_writes else None,
                    "issue_writes": bool(auth and auth.can_write_issues),
                    "issue_write_session": bool(auth and auth.issue_token(self.headers.get("Cookie"))),
                })
            if path == "/api/issue-detail":
                try:
                    params = parse_qs(url.query, max_num_fields=3)
                    source_id = params.get("id", [""])[0]
                    page = int(params.get("page", ["1"])[0])
                    return self.json(HTTPStatus.OK, issue_detail.get(source_id, page=page, allow_stale=True))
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
                return self.json(HTTPStatus.OK, {"revisions": [dict(row, brief=goal_brief(row)) for row in rows]})
            if path == "/healthz":
                return self.json(HTTPStatus.OK, {"ok": True})
            if path == "/api/timeline":
                feed = pr_additions.timeline(timeline.get())
                return self.json(HTTPStatus.OK, feed)
            if path == "/api/workers":
                feed = task_sources.assigned_issues()
                sources = github_sources.get()
                assigned = [dict(row, claimed_at=most_recent_assignment(sources.get(row["source_id"], {}), row["assignees"]))
                            for row in feed["github_assigned"]]
                user = auth.user(self.headers.get("Cookie")) if auth else None
                reviewer_id = user.id if user and user.id in maintainer_ids else None
                return self.json(HTTPStatus.OK, {**workers.get(reviewer_id=reviewer_id), **feed,
                                                 "github_assigned": assigned, "github_sources": sources})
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
                feed = task_sources.search(query, kind, int(offset), subjects=subjects, goal_types=goal_types, folders=folders)
                if feed["error"] and not feed["sources"]:
                    return self.json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "The Physlib task list is unavailable."})
                user = auth.user(self.headers.get("Cookie")) if auth else None
                voter, cookie = self.voter(user)
                scores = board.source_vote_totals([task["id"] for task in feed["tasks"]], voter)
                return self.json(HTTPStatus.OK, {**feed, "tasks": [
                    {**task, **scores[task["id"]]} for task in feed["tasks"]
                ]}, cookie)
            if path == "/api/issues":
                feed = issues.get()
                counts = board.issue_upvotes()
                claimed = issue_claims.active()
                return self.json(HTTPStatus.OK, {**feed, "issues": [
                    dict(issue, upvotes=counts.get(issue["number"], 0), **claimed.get(issue["number"], {}))
                    for issue in feed["issues"]
                ]})
            match = re.fullmatch(r"/briefs/([a-zA-Z0-9_-]+)\.txt", path)
            if match:
                goal = next((row for row in board.get(hosted=hosted)["goals"] if row["id"] == match[1]), None)
                if goal:
                    if goal["approval_required"]:
                        try:
                            revisions = parse_qs(url.query, keep_blank_values=True, max_num_fields=4).get("revision")
                            revision = None
                            if revisions is not None:
                                if len(revisions) != 1 or not re.fullmatch(r"[1-9][0-9]{0,18}", revisions[0]):
                                    raise ValueError("Choose a valid goal revision.")
                                revision = int(revisions[0])
                            goal = board.dispatchable_goal(goal["id"], revision, hosted=hosted)
                        except GoalConflict as error:
                            return self.json(HTTPStatus.CONFLICT, {"error": str(error)})
                        except ValueError as error:
                            return self.json(HTTPStatus.BAD_REQUEST, {"error": str(error)})
                    source_id = goal.get("source_id")
                    issue = None
                    if source_id and re.fullmatch(r"(?:website-)?issue-[1-9][0-9]{0,8}", source_id):
                        try:
                            issue = issue_detail.get(source_id, allow_stale=True)["issue"]
                        except (OSError, ValueError, KeyError):
                            pass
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

        def official_task(self, source_id):
            if not isinstance(source_id, str) or not 0 < len(source_id) <= 512:
                raise ValueError("Choose a valid Physlib task source.")
            task, unavailable = task_sources.get(source_id)
            if task is not None:
                return task
            if unavailable:
                raise TaskCatalogUnavailable("Physlib tasks are unavailable. Try again shortly.")
            raise ValueError("Choose a task from the current Physlib task list.")

        def do_POST(self):
            path = urlsplit(self.path).path
            if path not in {"/auth/github/logout", "/api/vote", "/api/source-vote", "/api/source-goal", "/api/goals", "/api/goals/edit", "/api/goals/queue", "/api/directions",
                            "/api/directions/edit", "/api/directions/delete", "/api/workers/review", "/api/workers/invite", "/api/workers/report", "/api/issue-claims/invite",
                            "/api/issue-claims", "/api/issue-claims/release", "/api/issue-write"}:
                return self.json(HTTPStatus.NOT_FOUND, {"error": "Page not found."})
            if self.headers.get("Sec-Fetch-Site") == "cross-site":
                return self.json(HTTPStatus.FORBIDDEN, {"error": "Open the goal board to make changes."})
            if public_read_only:
                if self.headers.get("Origin") != public_origin:
                    return self.json(HTTPStatus.FORBIDDEN, {"error": "Open the Arena to make changes."})
                return self.json(HTTPStatus.FORBIDDEN, {"error": "This Arena is read-only."})
            if path == "/api/workers/report":
                try:
                    scheme, _, token = self.headers.get("Authorization", "").partition(" ")
                    if scheme.lower() != "bearer" or not token:
                        return self.json(HTTPStatus.UNAUTHORIZED, {"error": "A worker credential is required."})
                    payload = self.read_json()
                    with assignment_lock:
                        result = workers.report(token, payload, validate_task=validate_pairing)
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
                    scheme, _, token = self.headers.get("Authorization", "").partition(" ")
                    if scheme.lower() != "bearer" or not token:
                        return self.json(HTTPStatus.UNAUTHORIZED, {"error": "An Arena claim ticket is required."})
                    payload = self.read_json()
                    if path == "/api/issue-claims":
                        return self.json(HTTPStatus.OK, issue_claims.claim(token, payload, issues.get))
                    if payload:
                        raise ValueError("Send an empty JSON object to release the issue.")
                    return self.json(HTTPStatus.OK, issue_claims.release(token))
                except IssueClaimError as error:
                    return self.json(error.status, {"error": str(error)})
                except ValueError as error:
                    return self.json(HTTPStatus.BAD_REQUEST, {"error": str(error)})
            if public_origin and self.headers.get("Origin") != public_origin:
                return self.json(HTTPStatus.FORBIDDEN, {"error": "Open the Arena to make changes."})
            if sign_in_required and auth is None:
                return self.json(HTTPStatus.UNAUTHORIZED, {"error": "Sign in with GitHub to make changes."})
            if path == "/auth/github/logout":
                cookie = auth.logout(self.headers.get("Cookie")) if auth else None
                return self.json(HTTPStatus.OK, {"ok": True}, session_cookie=cookie)
            user = auth.user(self.headers.get("Cookie")) if auth else None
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
                    source_id = payload.get("source_id")
                    result = write_issue(source_id, payload.get("action"), payload, token)
                    issue_detail.invalidate(source_id)
                    return self.json(HTTPStatus.OK, result)
                except IssueWriteError as error:
                    return self.json(error.status, {"error": str(error)})
                except ValueError as error:
                    return self.json(HTTPStatus.BAD_REQUEST, {"error": str(error)})
            voter, cookie = self.voter(user)
            maintainer_id = user.id if user and user.id in maintainer_ids else None
            if path == "/api/workers/review":
                if maintainer_id is None:
                    return self.json(HTTPStatus.FORBIDDEN, {"error": "A verified Arena maintainer must review the result."})
                try:
                    payload = self.read_json()
                    with assignment_lock:
                        goal = board.dispatchable_goal(payload.get("goal_id"), payload.get("revision"),
                                                       hosted=True, require_revision=True)
                        if not goal["approval"]:
                            raise WorkerError("Result decisions require an approved native Arena ticket.", 409)
                        workers.review(payload, reviewer_id=maintainer_id, reviewer_login=user.login)
                    return self.json(HTTPStatus.OK, workers.get(reviewer_id=maintainer_id), cookie)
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
                    return self.json(HTTPStatus.CREATED, issue_claims.invite(voter, self.read_json()), cookie)
                except IssueClaimError as error:
                    return self.json(error.status, {"error": str(error)}, cookie)
                except ValueError as error:
                    return self.json(HTTPStatus.BAD_REQUEST, {"error": str(error)}, cookie)
            if path == "/api/workers/invite":
                try:
                    payload = self.read_json()
                    with assignment_lock:
                        goal, issue = dispatchable_goal(payload.get("goal_id"), payload.get("revision"),
                                                        require_revision=True)
                        brief = goal_brief(goal, issue)
                        invite = workers.invite(goal["id"], owner=payload.get("owner"),
                                                owner_github=user.login if user else None,
                                                revision=goal["revision"], brief=brief,
                                                approved_at=goal["approval"]["approved_at"] if goal["approval"] else None,
                                                claimant_id=user.id if user and goal["approval"] else None)
                    return self.json(HTTPStatus.CREATED, {**invite, "brief": brief}, cookie)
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
                ticket_change = path in {"/api/goals", "/api/goals/edit"}
                payload = self.read_json(limit=MAX_TICKET_JSON_BYTES) if ticket_change else self.read_json()
                if ticket_change and "roadmap" in payload and not isinstance(payload["roadmap"], str):
                    raise ValueError("Roadmap must be text.")
                editor_login = user.login if user else None
                if path == "/api/source-vote":
                    task = self.official_task(payload.get("id"))
                    return self.json(HTTPStatus.OK, board.source_vote(voter, task["id"], payload.get("value"),
                                                                      voter_login=editor_login), cookie)
                elif path == "/api/source-goal":
                    task = self.official_task(payload.get("id"))
                    source, issue = task_record_links(task)
                    subfield = task.get("subfield")
                    category = subfield if isinstance(subfield, str) and subfield.strip() else task["source"]
                    created = board.propose(voter, task["title"][:160], category[:64], task["summary"][:2500], "",
                                            issue=issue, source=source, source_workspace=True)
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
                        source, issue = task_record_links(self.official_task(source_id))
                    elif number is not None:
                        if type(number) is not int or number < 1:
                            raise ValueError("Choose a valid Physlib issue number.")
                        feed = issues.get()
                        linked = next((item for item in feed["issues"] if item["number"] == number), None)
                        if linked is None:
                            if feed["error"] and not feed["issues"]:
                                return self.json(HTTPStatus.SERVICE_UNAVAILABLE,
                                                 {"error": "Physlib issues are unavailable. Try again shortly."}, cookie)
                            raise ValueError("Choose an issue from the available Physlib issues.")
                        issue = (number, f"Physlib issue #{number} · {linked['title']}", linked["url"])
                    created = board.propose(voter, payload.get("title"), payload.get("category"),
                                            payload.get("description"), payload.get("evidence"), issue=issue,
                                            source=source, queued=payload.get("queued", False),
                                            author_login=editor_login, roadmap=payload.get("roadmap", ""),
                                            goal_type=payload.get("goal_type"), hosted=hosted)
                elif path in {"/api/goals/edit", "/api/goals/queue"}:
                    with assignment_lock:
                        if path == "/api/goals/queue":
                            board.set_goal_queued(voter, payload.get("id"), payload.get("queued"),
                                                  revision=payload.get("revision"), editor_login=editor_login,
                                                  hosted=hosted, maintainer_id=maintainer_id,
                                                  goal_locked=goal_locks() if hosted else None)
                        else:
                            board.edit_goal(voter, payload.get("id"), payload.get("title"), payload.get("category"),
                                            payload.get("description"), payload.get("evidence"),
                                            queued=payload.get("queued"), revision=payload.get("revision"),
                                            goal_locked=goal_locks(), editor_login=editor_login,
                                            roadmap=payload.get("roadmap"), hosted=hosted)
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
            self.json(HTTPStatus.OK, board_payload(board, voter, created, goal_locked=goal_locks(),
                                                  hosted=hosted, is_maintainer=maintainer_id is not None), cookie)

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
    parser.add_argument("--public-read-only", action="store_true", help="Serve public Arena views without GitHub sign-in or writes.")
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
    if args.public_origin and not args.public_read_only:
        try:
            auth = GithubAuth(args.database.with_name("github-auth.sqlite3"), args.github_client_id_file.read_text().strip(),
                              args.github_client_secret_file.read_text().strip(), args.public_origin, args.cookie_path,
                              issue_writes=args.github_issue_writes)
        except (OSError, ValueError) as error:
            parser.error(str(error))
    try:
        handler = make_handler(
            Board(args.database), ActivityFeed(cache_path=args.database.with_name("activity-cache.json")),
            frontend_dir=args.frontend_dir, auth=auth, public_origin=args.public_origin, cookie_path=args.cookie_path,
            preview_writes=not args.public_read_only, maintainer_ids=args.maintainer_github_id,
        )
    except ValueError as error:
        parser.error(str(error))
    with ThreadingHTTPServer(("127.0.0.1", args.port), handler) as server:
        print(f"Physlib Arena at http://127.0.0.1:{server.server_port}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
