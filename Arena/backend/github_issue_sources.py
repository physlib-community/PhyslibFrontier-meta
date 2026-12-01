"""Last-good GitHub issue metadata for Arena task sources."""

from concurrent.futures import ThreadPoolExecutor
import re
from threading import Lock, Thread
from time import monotonic
from urllib.parse import urlencode

from github_support import load_snapshot, read_github_graphql, read_github_json, save_snapshot, timestamp
from task_sources import ASSIGNED_LIMIT, GITHUB_LOGIN


REPOSITORIES = {
    "issue": "leanprover-community/physlib",
    "website-issue": "Kernel-Science/physlib-website",
}
REFRESH_SECONDS = 900
RETRY_SECONDS = 30
MAX_PAGES = 3
EDIT_BATCH_SIZE = 100


def _login(value):
    return value if isinstance(value, str) and GITHUB_LOGIN.fullmatch(value) else None


def _metadata(reporter, assignees, updated_at, *, created_at=None, assignments=None, comments=None, last_edited_at=None):
    result = {"reporter": _login(reporter), "assignees": list(dict.fromkeys(filter(None, map(_login, assignees))))}
    for field, value in (("created_at", created_at), ("updated_at", updated_at), ("last_edited_at", last_edited_at)):
        if timestamp(value) is not None:
            result[field] = value
    if type(comments) is int and comments >= 0:
        result["comments"] = comments
    matched = _current_assignments(assignments, result["assignees"])
    if matched:
        result["assignments"] = matched
    return result


def _user_login(user):
    return user.get("login") if isinstance(user, dict) else None


def _current_assignments(assignments, assignees):
    if not isinstance(assignments, dict):
        return {}
    current = {}
    for login in assignees:
        name = login.casefold()
        event = assignments.get(name)
        if not isinstance(event, dict) or timestamp(event.get("claimed_at")) is None:
            continue
        current[name] = {"claimed_at": event["claimed_at"], "assigner": _login(event.get("assigner"))}
    return current


def most_recent_assignment(source, assignees):
    current = _current_assignments(source.get("assignments"), assignees)
    return max((item["claimed_at"] for item in current.values()), key=timestamp, default=None)


def fetch_assignment_events(repository, number, assignees, reader=read_github_json):
    current = {name.casefold() for name in assignees}
    latest = {}
    incomplete = set()
    for page in range(1, MAX_PAGES + 1):
        query = urlencode({"per_page": 100, "page": page})
        url = f"https://api.github.com/repos/{repository}/issues/{number}/events?{query}"
        rows, has_next = reader(url, "PhyslibArena-issue-sources")
        if not isinstance(rows, list):
            raise ValueError("GitHub assignment events were incomplete.")
        for row in rows:
            if not isinstance(row, dict) or row.get("event") not in ("assigned", "unassigned"):
                continue
            assignee = _login(_user_login(row.get("assignee")))
            if assignee is None or (name := assignee.casefold()) not in current:
                continue
            instant, event_id = timestamp(row.get("created_at")), row.get("id")
            if instant is None or type(event_id) is not int or event_id < 1:
                incomplete.add(name)
                continue
            order = (instant, event_id)
            if name not in latest or order > latest[name][0]:
                latest[name] = order, row
        if not has_next:
            break
    else:
        raise ValueError("GitHub assignment history exceeded the page limit.")
    return {
        name: {"claimed_at": row["created_at"], "assigner": _login(_user_login(row.get("assigner")))}
        for name, (_, row) in latest.items()
        if name not in incomplete and row["event"] == "assigned"
    }


def fetch_repository(prefix, repository, reader=read_github_json):
    sources = {}
    for page in range(1, MAX_PAGES + 1):
        query = urlencode({"state": "open", "per_page": 100, "page": page})
        url = f"https://api.github.com/repos/{repository}/issues?{query}"
        rows, has_next = reader(url, "PhyslibArena-issue-sources")
        if not isinstance(rows, list):
            raise ValueError("GitHub issue metadata was incomplete.")
        for row in rows:
            if not isinstance(row, dict) or "pull_request" in row or row.get("state") != "open":
                continue
            number, assignees = row.get("number"), row.get("assignees")
            if type(number) is not int or number < 1 or not isinstance(assignees, list):
                continue
            sources[f"{prefix}-{number}"] = _metadata(_user_login(row.get("user")), map(_user_login, assignees),
                                                     row.get("updated_at"), created_at=row.get("created_at"),
                                                     comments=row.get("comments"))
        if not has_next:
            break
    return sources


def fetch_issue_details(repository, numbers, reader=read_github_graphql):
    owner, name = repository.split("/", 1)
    details = {}
    for start in range(0, len(numbers), EDIT_BATCH_SIZE):
        batch = numbers[start:start + EDIT_BATCH_SIZE]
        fields = " ".join(
            f"issue{number}: issue(number: {number}) {{ number title lastEditedAt "
            "closedByPullRequestsReferences(first: 10) { nodes { url isDraft createdAt state author { login } } } }"
            for number in batch
        )
        query = f"query ($owner: String!, $name: String!) {{ repository(owner: $owner, name: $name) {{ {fields} }} }}"
        data = reader(query, {"owner": owner, "name": name}, "PhyslibArena-issue-sources")
        if data is None:
            break
        repo = data.get("repository")
        if not isinstance(repo, dict):
            raise ValueError("GitHub issue details were incomplete.")
        for number in batch:
            row = repo.get(f"issue{number}")
            if not isinstance(row, dict) or row.get("number") != number or "lastEditedAt" not in row:
                continue
            linked = (row.get("closedByPullRequestsReferences") or {}).get("nodes", [])
            open_prs = [pr for pr in linked if isinstance(pr, dict) and pr.get("state") == "OPEN"
                        and isinstance(pr.get("url"), str)
                        and re.fullmatch(r"https://github\.com/[^/]+/[^/]+/pull/[1-9][0-9]*", pr["url"])
                        and timestamp(pr.get("createdAt"))]
            pr = max(open_prs, key=lambda pr: (not pr.get("isDraft"), timestamp(pr["createdAt"])), default=None)
            details[number] = {"last_edited_at": row["lastEditedAt"], "active_pr": {
                "title": row["title"],
                "author": _login(_user_login(pr.get("author"))),
                "created_at": pr["createdAt"],
                "draft": bool(pr["isDraft"]),
                "url": pr["url"],
            } if pr else None}
    return details


def _cached_sources(path):
    cache = load_snapshot(path)
    if not isinstance(cache, dict):
        return {}
    return {
        key: _metadata(value.get("reporter"), value["assignees"], value.get("updated_at"),
                       created_at=value.get("created_at"), assignments=value.get("assignments"),
                       comments=value.get("comments"), last_edited_at=value.get("last_edited_at"))
        for key, value in cache.items()
        if re.fullmatch(r"(?:issue|website-issue)-[1-9][0-9]*", key)
        and isinstance(value, dict) and isinstance(value.get("assignees"), list)
    }


class GithubIssueSources:
    def __init__(self, cache_path=None, *, fetch=fetch_repository, fetch_assignments=fetch_assignment_events,
                 fetch_details=fetch_issue_details, clock=monotonic):
        self.cache_path = cache_path
        self.fetch = fetch
        self.fetch_assignments = fetch_assignments
        self.fetch_details = fetch_details
        self.clock = clock
        self.lock = Lock()
        self.sources = _cached_sources(cache_path)
        self.next_refresh = 0
        self.refreshing = False

    def _refresh(self):
        refreshed = {}
        try:
            with ThreadPoolExecutor(max_workers=len(REPOSITORIES)) as pool:
                requests = {prefix: pool.submit(self.fetch, prefix, repository)
                            for prefix, repository in REPOSITORIES.items()}
                for prefix, request in requests.items():
                    try:
                        refreshed[prefix] = request.result()
                    except (OSError, ValueError):
                        # A failure for one repo leaves only that repo's cached entries in place.
                        continue
                detail_requests = {prefix: pool.submit(self.fetch_details, REPOSITORIES[prefix],
                                                      [int(key.rsplit("-", 1)[1]) for key in rows])
                                 for prefix, rows in refreshed.items() if rows}
                self._refresh_assignments(refreshed, pool)
                self._refresh_details(refreshed, detail_requests)
            if refreshed:
                sources = {key: value for key, value in self.sources.items()
                           if key.rsplit("-", 1)[0] not in refreshed}
                for rows in refreshed.values():
                    sources.update(rows)
                save_snapshot(self.cache_path, sources)
                with self.lock:
                    self.sources = sources
        finally:
            with self.lock:
                self.next_refresh = self.clock() + (REFRESH_SECONDS if refreshed else RETRY_SECONDS)
                self.refreshing = False

    def _refresh_assignments(self, refreshed, pool):
        candidates = [(source_id, row) for rows in refreshed.values() for source_id, row in rows.items()
                      if row["assignees"]]
        requests = {}
        for source_id, row in candidates[:ASSIGNED_LIMIT]:
            prefix, number = source_id.rsplit("-", 1)
            requests[source_id] = pool.submit(self.fetch_assignments, REPOSITORIES[prefix], number, row["assignees"])
        for source_id, row in candidates:
            try:
                assignments = requests[source_id].result() if source_id in requests else None
            except (OSError, ValueError):
                assignments = None
            if assignments is None:
                # A changed issue can contain a fresh reassignment of the same handle.
                cached = self.sources.get(source_id, {})
                if row.get("updated_at") and row["updated_at"] == cached.get("updated_at"):
                    assignments = cached.get("assignments")
            matched = _current_assignments(assignments, row["assignees"])
            if matched:
                row["assignments"] = matched

    def _refresh_details(self, refreshed, requests):
        for prefix, request in requests.items():
            try:
                details = request.result()
            except (OSError, ValueError):
                details = {}
            for source_id, row in refreshed[prefix].items():
                number = int(source_id.rsplit("-", 1)[1])
                detail = details.get(number)
                if detail is not None:
                    row["active_pr"] = detail["active_pr"]
                else:
                    cached = self.sources.get(source_id, {})
                    if row.get("updated_at") and row["updated_at"] == cached.get("updated_at"):
                        detail = cached
                if detail and timestamp(detail.get("last_edited_at")) is not None:
                    row["last_edited_at"] = detail["last_edited_at"]

    def get(self):
        with self.lock:
            if not self.refreshing and self.clock() >= self.next_refresh:
                self.refreshing = True
                Thread(target=self._refresh, daemon=True).start()
            return self.sources
