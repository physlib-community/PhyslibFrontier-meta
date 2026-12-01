"""Public Physlib issues available for the Arena's agent handoff."""

import json
from pathlib import Path
import re
from threading import Lock, Thread
from time import monotonic
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from github_support import load_snapshot, read_github_json, save_snapshot


REPOSITORY = "leanprover-community/physlib"
ISSUE_URL = f"https://github.com/{REPOSITORY}/issues/"
ISSUE_PATH = re.compile(re.escape(ISSUE_URL) + r"([1-9][0-9]*)")
LIMIT = 25
SUMMARY_LIMIT = 320
MAX_TASK_BYTES = 1_000_000
HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
TASKS_URL = "https://physlib.io/api/tasks?" + urlencode({
    "kind": "issue", "repository": "library", "unassigned": "true", "limit": LIMIT,
})


def _summary(value):
    if not isinstance(value, str):
        return ""
    summary = " ".join(HTML_COMMENT.sub(" ", value).split())
    if len(summary) <= SUMMARY_LIMIT:
        return summary
    head = summary[:SUMMARY_LIMIT - 1]
    return (head.rsplit(" ", 1)[0] if " " in head else head) + "…"


def _record(title, url, number=None, summary=None):
    match = ISSUE_PATH.fullmatch(url) if isinstance(url, str) else None
    if not match or not isinstance(title, str) or not title.strip():
        return None
    issue_number = int(match[1])
    if number is not None and (type(number) is not int or number != issue_number):
        return None
    issue = {"number": issue_number, "title": " ".join(title.split()), "url": url}
    if text := _summary(summary):
        issue["summary"] = text
    return issue


def _official():
    request = Request(TASKS_URL, headers={"Accept": "application/json", "User-Agent": "PhyslibArena-issues"})
    with urlopen(request, timeout=4) as response:
        raw = response.read(MAX_TASK_BYTES + 1)
    if len(raw) > MAX_TASK_BYTES:
        raise ValueError("Physlib Tasks returned an oversized response")
    payload = json.loads(raw)
    if not isinstance(payload, dict) or not isinstance(payload.get("sources"), dict) or (
            payload["sources"].get("libraryIssues") is not True or not isinstance(payload.get("tasks"), list)):
        raise ValueError("Physlib Tasks did not verify its open issue list")
    issues = {}
    for task in payload["tasks"]:
        if not isinstance(task, dict) or task.get("repository") != REPOSITORY or task.get("assignees") != []:
            continue
        kinds = task.get("kinds")
        if not isinstance(kinds, list) or "issue" not in kinds:
            continue
        if issue := _record(task.get("title"), task.get("url"), summary=task.get("summary")):
            issues.setdefault(issue["number"], issue)
    if not issues and payload.get("total") != 0:
        raise ValueError("Physlib Tasks returned no recognizable issue records")
    return list(issues.values())[:LIMIT]


def _github():
    issues = {}
    for page in (1, 2):
        query = urlencode({"state": "open", "assignee": "none", "per_page": 100, "page": page})
        rows, has_next = read_github_json(f"https://api.github.com/repos/{REPOSITORY}/issues?{query}", "PhyslibArena-issues")
        if not isinstance(rows, list):
            raise ValueError("GitHub returned an invalid issue list")
        for row in rows:
            if not isinstance(row, dict) or "pull_request" in row or row.get("state") != "open" or row.get("assignees") != []:
                continue
            if issue := _record(row.get("title"), row.get("html_url"), row.get("number"), row.get("body")):
                issues.setdefault(issue["number"], issue)
        if not has_next or len(issues) >= LIMIT:
            return list(issues.values())[:LIMIT]
    if not issues:
        raise ValueError("GitHub did not return any open issues in the bounded scan")
    return list(issues.values())[:LIMIT]


def _fetch_issues():
    try:
        return _official()
    except (OSError, ValueError):
        return _github()


def _saved_issues(path):
    snapshot = load_snapshot(path)
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get("issues"), list):
        return None
    records = snapshot["issues"]
    if len(records) > LIMIT or any(not isinstance(item, dict) or
            _record(item.get("title"), item.get("url"), item.get("number"), item.get("summary")) != item
            for item in records):
        return None
    return records


class IssuesFeed:
    def __init__(self, fetch=_fetch_issues, clock=monotonic, ttl=300, *, cache_path: Path | None = None):
        self._fetch = fetch
        self._clock = clock
        self._ttl = ttl
        self._cache_path = cache_path
        self._lock = Lock()
        self._next_refresh = 0
        self._refreshing = False
        self._issues = _saved_issues(cache_path)
        self._stale = self._issues is not None
        self._error = False

    def _refresh(self):
        try:
            issues = self._fetch()
        except (OSError, ValueError):
            with self._lock:
                self._stale = self._issues is not None
                self._error = True
                self._next_refresh = self._clock() + min(self._ttl, 30)
                self._refreshing = False
        else:
            save_snapshot(self._cache_path, {"issues": issues})
            with self._lock:
                self._issues = issues
                self._stale = self._error = False
                self._next_refresh = self._clock() + self._ttl
                self._refreshing = False

    def _response(self):
        return {"issues": [dict(issue) for issue in self._issues or ()],
                "stale": self._stale, "error": self._error}

    def get(self):
        with self._lock:
            if self._refreshing or self._clock() < self._next_refresh:
                return self._response()
            self._refreshing = True
            if self._issues is not None or self._error:
                self._stale = self._issues is not None
                Thread(target=self._refresh, daemon=True).start()
                return self._response()
        self._refresh()
        with self._lock:
            return self._response()
