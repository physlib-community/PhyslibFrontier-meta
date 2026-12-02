"""Public events from the native, revision-bound Arena workflow."""

from contextlib import closing
from datetime import datetime, timedelta, timezone
import re
import sqlite3
from threading import Lock, Thread
from time import monotonic
from urllib.error import HTTPError
from urllib.parse import quote, urlencode

from board import sample_author
from github_support import read_github_json, timestamp


DAYS = 180
REPOSITORY = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9-]{0,38}/[a-zA-Z0-9_.-]+")
PATH_COMPONENT = re.compile(r"[a-zA-Z0-9_-][a-zA-Z0-9_.-]*")
NEWEST_FIRST = {"task": 0, "revision": 1, "queued": 2, "approval": 3,
                "claim": 4, "report": 5, "submission": 6, "verdict": 7}
SHA = re.compile(r"[0-9a-f]{40}")
LEGACY_REPOSITORIES = {
    "leanprover-community/physlib", "lean-phys-community/physlib",
    "kernel-science/physlib", "kernel-science/physlib-website",
    "physlib-community/physlibfrontier-meta",
}

# Bound worker activity to the persisted revision and native task. Imported
# issue workers can be revision-bound too, so revision alone is insufficient.
NATIVE_REVISIONS = """
    WITH native AS (
        SELECT r.goal_id, r.revision, r.title, r.category, r.queued, r.saved_at, r.editor_login, r.sample_editor,
               g.author_voter, g.author_login, g.goal_type,
               LAG(r.queued, 1, 0) OVER (PARTITION BY r.goal_id ORDER BY r.revision) AS was_queued
        FROM goal_revisions r JOIN goals g ON g.id = r.goal_id
        WHERE COALESCE(g.source_id, '') = '' AND g.issue_number IS NULL AND g.source_workspace = 0
          AND COALESCE(r.source_id, '') = '' AND r.issue_number IS NULL
    )
"""

BOARD_EVENTS = NATIVE_REVISIONS + """
    SELECT n.goal_id, n.revision, n.title, n.category, n.goal_type, n.author_voter, n.author_login,
           CASE WHEN n.revision = 1 THEN 'task' ELSE 'revision' END AS kind,
           n.saved_at AS date, n.editor_login AS login, n.sample_editor AS sample_editor
    FROM native n WHERE julianday(n.saved_at) >= julianday(?)
    UNION ALL
    SELECT n.goal_id, n.revision, n.title, n.category, n.goal_type, n.author_voter, n.author_login,
           'approval', a.approved_at, a.approver_login, NULL
    FROM native n JOIN goal_approvals a ON a.goal_id = n.goal_id AND a.revision = n.revision
    WHERE julianday(a.approved_at) >= julianday(?)
    UNION ALL
    SELECT n.goal_id, n.revision, n.title, n.category, n.goal_type, n.author_voter, n.author_login,
           'queued', n.saved_at, n.editor_login, n.sample_editor
    FROM native n LEFT JOIN goal_approvals a ON a.goal_id = n.goal_id AND a.revision = n.revision
    WHERE n.queued = 1 AND n.was_queued = 0 AND a.goal_id IS NULL
      AND julianday(n.saved_at) >= julianday(?)
"""

WORKER_EVENTS = NATIVE_REVISIONS + """
    , attempts AS (
        SELECT n.goal_id, n.revision, n.title, n.category, n.goal_type, n.author_voter, n.author_login,
               w.id AS worker_id, w.owner_github, w.token_hash LIKE 'arena-example:%' AS sample_worker,
               w.name, w.claimed_at, w.evidence_url, w.total_steps
        FROM native n JOIN worker_store.oracle_workers w ON w.goal_id = n.goal_id AND w.revision = n.revision
    )
    SELECT w.goal_id, w.revision, w.title, w.category, w.goal_type, w.author_voter, w.author_login,
           'claim' AS kind, w.claimed_at AS seconds, w.worker_id, w.name, w.owner_github AS login,
           w.sample_worker, NULL AS detail, NULL AS evidence_url, NULL AS summary,
           NULL AS completed_steps, w.total_steps
    FROM attempts w WHERE w.claimed_at >= ?
    UNION ALL
    SELECT w.goal_id, w.revision, w.title, w.category, w.goal_type, w.author_voter, w.author_login,
           CASE WHEN u.status = 'evidence-ready' AND (u.summary != '' OR u.evidence_url IS NOT NULL)
                THEN 'submission' ELSE 'report' END,
           u.recorded_at, w.worker_id, u.name, w.owner_github, w.sample_worker, u.status, u.evidence_url, u.summary, u.completed_steps, w.total_steps
    FROM attempts w JOIN worker_store.worker_updates u ON u.worker_id = w.worker_id
    WHERE u.recorded_at >= ?
      AND (u.summary != '' OR u.evidence_url IS NOT NULL OR u.completed_steps IS NOT NULL
           OR u.status IN ('blocked', 'done', 'evidence-ready'))
    UNION ALL
    SELECT w.goal_id, w.revision, w.title, w.category, w.goal_type, w.author_voter, w.author_login,
           'verdict', r.reviewed_at, w.worker_id, NULL, r.reviewer_login, w.sample_worker,
           r.decision, w.evidence_url, r.reason, NULL, w.total_steps
    FROM attempts w JOIN worker_store.worker_reviews r ON r.worker_id = w.worker_id
    WHERE r.reviewed_at >= ?
"""


def native_worker_feed(board, payload):
    with closing(board.connect()) as conn:
        native = {(row["goal_id"], row["revision"]) for row in
                  conn.execute(NATIVE_REVISIONS + " SELECT goal_id, revision FROM native")}
    return {**payload, **{key: [row for row in payload[key] if (row["goal_id"], row["revision"]) in native]
                           for key in ("workers", "events")}}


def snapshot(board, workers, library=None, *, now=None):
    """Build the UTC timeline and events from the saved board and reports."""
    now = now or datetime.now(timezone.utc)
    last = now.date()
    first = last - timedelta(days=DAYS - 1)
    cutoff = datetime.combine(first, datetime.min.time(), tzinfo=timezone.utc)
    board_uri = board.database.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(board_uri, uri=True)) as conn, conn:
        conn.row_factory = sqlite3.Row
        conn.execute("ATTACH DATABASE ? AS worker_store", (workers.path.resolve().as_uri() + "?mode=ro",))
        conn.execute("BEGIN")
        board_rows = conn.execute(BOARD_EVENTS, (cutoff.isoformat(),) * 3).fetchall()
        worker_rows = conn.execute(WORKER_EVENTS, (cutoff.timestamp(),) * 3).fetchall()
    events = []
    for row in (*board_rows, *worker_rows):
        event = dict(row)
        author_login = event.pop("author_login")
        author_sample = sample_author(event.pop("author_voter"), author_login)
        sample = bool(event.pop("sample_worker", False) or author_sample)
        sample_editor = event.pop("sample_editor", None) or (author_sample if event["kind"] == "task" else None)
        if event["kind"] == "task" and not event["login"]:
            event["login"] = author_login
        if sample_editor and not event.get("name"):
            event["name"] = sample_editor
        if "seconds" in event:
            event["date"] = datetime.fromtimestamp(event.pop("seconds"), timezone.utc).isoformat()
        instant = timestamp(event["date"])
        if instant is not None and cutoff <= instant <= now:
            events.append({**event, "date": instant.astimezone(timezone.utc).isoformat(), "sample": sample})
    # Sort timestamp objects because ISO times with and without fractions do not
    # sort reliably when a fraction and a UTC offset follow the same second.
    events.sort(key=lambda item: (timestamp(item["date"]), NEWEST_FIRST[item["kind"]]), reverse=True)
    source = library.get() if library else {"state": "unconfigured", "commits": []}
    return {"scope": "frontier", "from": first.isoformat(), "through": last.isoformat(),
            "checked_at": now.isoformat(), "events": events, "library": source}


class UnavailableLibrary(ValueError):
    pass


class FrontierLibrary:
    """Optional, public GitHub history at the operator-selected Lean path."""

    def __init__(self, specification):
        repository, separator, path = specification.partition(":")
        if (not separator or not REPOSITORY.fullmatch(repository)
                or repository.lower() in LEGACY_REPOSITORIES
                or not all(PATH_COMPONENT.fullmatch(part) for part in path.split("/"))):
            raise ValueError("Use OWNER/REPOSITORY:Lean/path for a separate public Frontier library.")
        self.repository = repository
        self.path = path
        self.lock = Lock()
        self.next_refresh = 0
        self.pull_file_cache = {}
        self.refreshing = False
        self.state = {"state": "loading", "commits": []}

    def get(self):
        with self.lock:
            if not self.refreshing and monotonic() >= self.next_refresh:
                self.refreshing = True
                Thread(target=self.refresh, daemon=True).start()
            return {**self.state, "refreshing": self.refreshing}

    def fetch(self, suffix=""):
        return read_github_json(f"https://api.github.com/repos/{self.repository}{suffix}",
                                "PhyslibFrontierArena")

    def pull_requests(self, cutoff):
        # GitHub's pull list has no path filter. Inspect changed Lean files before
        # attributing a contribution to this library (including mixed PRs).
        pulls, limited = self.fetch("/pulls?state=all&sort=updated&direction=desc&per_page=30")
        records = []
        cache = {}
        for pull in pulls:
            number = pull["number"]
            merged = pull.get("merged_at")
            when = timestamp(merged or pull.get("updated_at"))
            if not isinstance(number, int) or not when or when < cutoff:
                continue
            if not merged and pull["state"] != "open":
                continue
            login = (pull.get("user") or {}).get("login")
            if not login:
                continue
            key = (number, pull.get("updated_at"))
            if key in self.pull_file_cache:
                files, has_more = self.pull_file_cache[key]
            else:
                files, has_more = self.fetch(f"/pulls/{number}/files?per_page=100")
            cache[key] = files, has_more
            limited |= has_more
            scoped = [f for f in files if f["filename"].endswith(".lean")
                      and (f["filename"] == self.path or f["filename"].startswith(self.path + "/"))]
            if not scoped:
                continue
            folders = sorted({f["filename"][len(self.path):].strip("/").split("/")[0].removesuffix(".lean")
                              for f in scoped} - {""})
            records.append({"number": number, "title": pull["title"], "author": login,
                            "date": when.astimezone(timezone.utc).isoformat(),
                            "state": "merged" if merged else "draft" if pull.get("draft") else "open",
                            "folders": folders,
                            "additions": None if has_more else sum(f["additions"] for f in scoped),
                            "url": f"https://github.com/{self.repository}/pull/{number}"})
        self.pull_file_cache = cache
        return records, limited

    def refresh(self):
        try:
            source, _ = self.fetch()
            if (source.get("visibility") != "public"
                    or source.get("full_name", "").lower() != self.repository.lower()
                    or (source.get("source") or {}).get("full_name", "").lower() in LEGACY_REPOSITORIES):
                raise UnavailableLibrary("Frontier library must be a public GitHub repository.")
            parent, _, name = self.path.rpartition("/")
            entries, _ = self.fetch("/contents/" + quote(parent))
            entry = next((row for row in entries if row.get("name") == name), {})
            if entry.get("type") == "dir" and SHA.fullmatch(entry.get("sha", "")):
                tree, _ = self.fetch(f"/git/trees/{entry['sha']}?recursive=1")
                has_lean = any(row.get("type") == "blob" and row["path"].endswith(".lean")
                               for row in tree.get("tree", []))
            else:
                has_lean = entry.get("type") == "file" and self.path.endswith(".lean")
            if not has_lean:
                raise UnavailableLibrary("Frontier library path must contain Lean source.")
            since = (datetime.now(timezone.utc) - timedelta(days=DAYS)).isoformat()
            commits, more = self.fetch("/commits?" + urlencode({"path": self.path, "since": since, "per_page": 100}))
            items = []
            repository_url = "https://github.com/" + self.repository
            for item in commits:
                commit = item["commit"]
                sha = item["sha"]
                when = timestamp(commit["committer"]["date"])
                if not SHA.fullmatch(sha) or when is None:
                    continue
                message = commit["message"].partition("\n")[0].strip()
                author = (item.get("author") or {}).get("login")
                items.append({"kind": "commit", "title": message or sha[:7], "login": author,
                              "date": when.astimezone(timezone.utc).isoformat(),
                              "evidence_url": f"{repository_url}/commit/{sha}"})
            pulls, pulls_limited = self.pull_requests(timestamp(since))
            state = {"state": "ready", "commits": items, "limited": more,
                     "pulls": pulls, "pulls_limited": pulls_limited,
                     "repository": self.repository, "path": self.path,
                     "repository_url": repository_url, "checked_at": datetime.now(timezone.utc).isoformat()}
        except UnavailableLibrary:
            state = {"state": "unavailable", "commits": []}
        except (OSError, ValueError, AttributeError, KeyError, TypeError) as error:
            if isinstance(error, HTTPError) and error.code in (404, 451):
                state = {"state": "unavailable", "commits": []}
            else:
                state = {**self.state, "state": "stale" if self.state.get("checked_at") else "unavailable"}
        with self.lock:
            self.state = state
            self.next_refresh = monotonic() + (1800 if state["state"] == "ready" else 300)
            self.refreshing = False
