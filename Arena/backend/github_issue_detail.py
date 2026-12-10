"""Read the public GitHub conversation for a Physlib source issue."""

from collections import OrderedDict, deque
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
import re
import subprocess
from threading import Lock
from time import monotonic
from urllib.parse import urlencode, urlsplit

from github_issue_sources import REPOSITORIES
from github_issue_writes import agent_prompt, prompt_comment_text
from github_support import MAX_BYTES, read_github_graphql, read_github_json, timestamp
from task_sources import GITHUB_LOGIN


SOURCE_ID = re.compile(r"(issue|website-issue)-([1-9][0-9]{0,8})")
USER_AGENT = "PhyslibArena-issue-detail"
COMMENTS_PER_PAGE = 25
EDITS_PER_ITEM = 10
CACHE_SECONDS = 30
CACHE_PAGES = 32
# Anyone can ask for any issue id, and each uncached lookup costs three
# GitHub API calls from the Arena's shared rate limit. Remember failures
# briefly and cap uncached lookups so requests can't use the limit up.
FAILURE_SECONDS = 60
FAILURE_ENTRIES = 1024
UPSTREAM_LOOKUPS = 120          # uncached lookups allowed ...
UPSTREAM_WINDOW_SECONDS = 600   # ... per this many seconds
HISTORY_QUERY = """
query ArenaIssueEditHistory($ids: [ID!]!, $limit: Int!) {
  nodes(ids: $ids) {
    id
    ... on Issue {
      lastEditedAt
      userContentEdits(first: $limit) { ...ArenaEditFields }
      timelineItems(first: 25, itemTypes: [CROSS_REFERENCED_EVENT]) {
        nodes {
          ... on CrossReferencedEvent {
            willCloseTarget
            source { ... on PullRequest { ...ArenaPRFields } }
          }
        }
      }
      closedByPullRequestsReferences(first: 25, includeClosedPrs: true) { nodes { ...ArenaPRFields } }
    }
    ... on IssueComment {
      lastEditedAt
      userContentEdits(first: $limit) { ...ArenaEditFields }
    }
  }
}

fragment ArenaEditFields on UserContentEditConnection {
  totalCount
  pageInfo { hasNextPage }
  nodes { id editedAt editor { login } diff deletedAt }
}
fragment ArenaPRFields on PullRequest {
  number title url state isDraft createdAt author { login }
}
"""


def parse_source_id(source_id):
    """Resolve an Arena source ID to a public, allow-listed GitHub issue."""
    match = SOURCE_ID.fullmatch(source_id) if isinstance(source_id, str) else None
    if match is None:
        raise ValueError("Choose a Physlib GitHub issue.")
    return REPOSITORIES[match[1]], int(match[2])


def _login(user):
    value = user.get("login") if isinstance(user, dict) else None
    return value if isinstance(value, str) and GITHUB_LOGIN.fullmatch(value) else None


def _date(value):
    return value if timestamp(value) is not None else None


def _text(value):
    return value if isinstance(value, str) else ""


def _history(node):
    listing = node.get("userContentEdits")
    if not isinstance(listing, dict) or not isinstance(listing.get("nodes"), list):
        return {"state": "unavailable", "edits": [], "has_more": False}
    edits = []
    for entry in listing["nodes"]:
        if not isinstance(entry, dict) or not isinstance(entry.get("id"), str) or not _date(entry.get("editedAt")):
            continue
        deleted = bool(entry.get("deletedAt"))
        edits.append({"id": entry["id"], "editor_login": _login(entry.get("editor")), "edited_at": entry["editedAt"],
                      "diff": entry.get("diff") if not deleted and isinstance(entry.get("diff"), str) else None,
                      "deleted": deleted})
    edits.sort(key=lambda edit: timestamp(edit["edited_at"]), reverse=True)
    page = listing.get("pageInfo")
    count = listing.get("totalCount")
    return {"state": "available", "edits": edits, "count": count if type(count) is int else len(edits),
            "has_more": bool(isinstance(page, dict) and page.get("hasNextPage") is True)}


def _prompt_revisions(body, history):
    edits = history["edits"]
    latest = edits[0]["diff"] if edits else None
    if latest is None or latest.replace("\r\n", "\n") != body.replace("\r\n", "\n"):
        return []
    revisions = []
    patch_headers = ("diff --git ", "@@ ", "--- ")
    for edit, previous in zip(edits, edits[1:]):
        newer = edit["diff"]
        older = previous["diff"]
        if newer is None or older is None or newer.startswith(patch_headers) or older.startswith(patch_headers):
            continue
        prompt = agent_prompt(newer)
        if prompt != agent_prompt(older):
            revisions.append({"id": edit["id"], "editor_login": edit["editor_login"],
                              "edited_at": edit["edited_at"], "prompt": prompt})
    return revisions


def _edit_details(rows, reader):
    ids = [row["node_id"] for row in rows if isinstance(row.get("node_id"), str)]
    if not ids:
        return {}
    try:
        data = reader(HISTORY_QUERY, {"ids": ids, "limit": EDITS_PER_ITEM}, USER_AGENT)
    except (OSError, ValueError):
        return {}
    nodes = data.get("nodes") if isinstance(data, dict) else None
    if not isinstance(nodes, list):
        return {}
    return {node["id"]: node for node in nodes if isinstance(node, dict) and isinstance(node.get("id"), str)}


def read_github_json_with_cli(url, user_agent):
    address = urlsplit(url)
    if address.scheme != "https" or address.netloc != "api.github.com" or not address.path.startswith("/repos/"):
        raise ValueError("Expected a GitHub repository API endpoint.")
    endpoint = address.path + ("?" + address.query if address.query else "")
    try:
        result = subprocess.run(["gh", "api", "--hostname", "github.com", "--include", endpoint],
                                capture_output=True, timeout=8, check=True)
        headers, separator, body = result.stdout.replace(b"\r\n", b"\n").partition(b"\n\n")
        if not separator or len(body) > MAX_BYTES:
            raise ValueError("GitHub CLI REST response was incomplete.")
        return json.loads(body), any(line.lower().startswith(b"link:") and b'rel="next"' in line
                                     for line in headers.splitlines())
    except (OSError, ValueError, subprocess.SubprocessError):
        return read_github_json(url, user_agent)


def read_github_graphql_with_cli(query, variables, user_agent):
    data = read_github_graphql(query, variables, user_agent)
    if data is not None:
        return data
    payload = json.dumps({"query": query, "variables": variables}).encode("utf-8")
    try:
        response = subprocess.run(["gh", "api", "graphql", "--method", "POST", "--input", "-"],
                                  input=payload, capture_output=True, timeout=8, check=True)
    except (OSError, subprocess.SubprocessError) as error:
        raise ValueError("GitHub CLI history was unavailable.") from error
    if len(response.stdout) > MAX_BYTES:
        raise ValueError("GitHub CLI history exceeded the response limit.")
    result = json.loads(response.stdout)
    if not isinstance(result, dict) or result.get("errors") or not isinstance(result.get("data"), dict):
        raise ValueError("GitHub CLI history was incomplete.")
    return result["data"]


def _body_fields(row, node):
    return {"body": _text(row.get("body")), "author_login": _login(row.get("user")),
            "created_at": _date(row.get("created_at")), "updated_at": _date(row.get("updated_at")),
            "last_edited_at": _date(node.get("lastEditedAt")), "history": _history(node)}


def _pull_requests(node):
    related = {}
    for event in (node.get("timelineItems") or {}).get("nodes", []):
        if isinstance(event, dict) and isinstance(event.get("source"), dict):
            pr = event["source"]
            if pr.get("url") and pr.get("state"):
                related[pr["url"]] = dict(pr, will_close=bool(event.get("willCloseTarget")))
    for pr in (node.get("closedByPullRequestsReferences") or {}).get("nodes", []):
        if isinstance(pr, dict) and pr.get("url") and pr.get("state"):
            related[pr["url"]] = dict(pr, will_close=True)
    return list(related.values())


class GithubIssueDetail:
    def __init__(self, *, rest=read_github_json, graphql=None, cli_history=False, clock=monotonic):
        self._rest = rest
        self._graphql = graphql or (read_github_graphql_with_cli if cli_history else read_github_graphql)
        self._clock = clock
        self._lock = Lock()
        self._cache = OrderedDict()
        self._generations = {}
        self._failures = OrderedDict()
        self._lookups = deque()

    def _fetch(self, source_id, repository, number, page):
        api = f"https://api.github.com/repos/{repository}/issues/{number}"
        url = f"https://github.com/{repository}/issues/{number}"
        params = urlencode({"per_page": COMMENTS_PER_PAGE, "page": page})
        with ThreadPoolExecutor(max_workers=2) as reads:
            issue_request = reads.submit(self._rest, api, USER_AGENT)
            comments_request = reads.submit(self._rest, f"{api}/comments?{params}", USER_AGENT)
            issue, _ = issue_request.result()
            comments, has_next = comments_request.result()
        if not isinstance(issue, dict) or issue.get("number") != number or "pull_request" in issue:
            raise KeyError(source_id)
        if _text(issue.get("html_url")).casefold() != url.casefold():
            raise KeyError(source_id)
        if not isinstance(comments, list) or any(not isinstance(comment, dict) or type(comment.get("id")) is not int
                                                 or comment["id"] < 1 for comment in comments):
            raise ValueError("GitHub issue comments were incomplete.")
        edits = _edit_details([issue, *comments], self._graphql)
        issue_node = edits.get(issue.get("node_id"), {})
        issue_fields = _body_fields(issue, issue_node)
        issue_fields.update(agent_prompt=agent_prompt(issue_fields["body"]),
                            prompt_revisions=_prompt_revisions(issue_fields["body"], issue_fields["history"]),
                            number=number, title=_text(issue.get("title")), url=url, state=issue.get("state"),
                            comment_count=issue.get("comments"),
                            assignees=[login for person in (issue.get("assignees") or []) if (login := _login(person))])
        return {"source_id": source_id, "issue": issue_fields, "pull_requests": _pull_requests(issue_node), "comments": [
            {"id": comment["id"], "url": f'{url}#issuecomment-{comment["id"]}',
             "prompt_text": prompt_comment_text(comment.get("body")),
             **_body_fields(comment, edits.get(comment.get("node_id"), {}))}
            for comment in comments
        ], "next_page": page + 1 if has_next else None}

    def get(self, source_id, *, page=1, allow_stale=False):
        repository, number = parse_source_id(source_id)
        if type(page) is not int or page < 1 or page > 10_000:
            raise ValueError("Choose a valid GitHub comment page.")
        key = (source_id, page)
        with self._lock:
            cached = self._cache.get(key)
            if cached and cached[0] > self._clock():
                self._cache.move_to_end(key)
                return deepcopy(cached[1])
            generation = self._generations.get(source_id, 0)
            failed = self._failures.get(key)
            if failed and failed[0] > self._clock():
                if allow_stale and cached:
                    return deepcopy(cached[1])
                raise failed[1]
            now = self._clock()
            while self._lookups and self._lookups[0] <= now - UPSTREAM_WINDOW_SECONDS:
                self._lookups.popleft()
            if len(self._lookups) >= UPSTREAM_LOOKUPS:
                if allow_stale and cached:
                    return deepcopy(cached[1])
                raise OSError("GitHub lookups are busy; try again in a few minutes.")
            self._lookups.append(now)
        try:
            result = self._fetch(source_id, repository, number, page)
        except (OSError, ValueError) as error:
            with self._lock:
                self._failures[key] = (self._clock() + FAILURE_SECONDS, error)
                self._failures.move_to_end(key)
                while len(self._failures) > FAILURE_ENTRIES:
                    self._failures.popitem(last=False)
                if allow_stale and (cached := self._cache.get(key)):
                    return deepcopy(cached[1])
            raise
        with self._lock:
            if generation == self._generations.get(source_id, 0):
                self._cache[key] = (self._clock() + CACHE_SECONDS, result)
                self._cache.move_to_end(key)
                if len(self._cache) > CACHE_PAGES:
                    self._cache.popitem(last=False)
        return deepcopy(result)

    def invalidate(self, source_id):
        parse_source_id(source_id)
        with self._lock:
            self._generations[source_id] = self._generations.get(source_id, 0) + 1
            for key in tuple(self._failures):
                if key[0] == source_id:
                    del self._failures[key]
            for key in tuple(self._cache):
                if key[0] == source_id:
                    del self._cache[key]
