"""Public GitHub HTTPS reads and atomic last-good snapshot storage."""

from datetime import datetime
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


MAX_BYTES = 5 * 1024 * 1024


def _github_request(url, user_agent, *, body=None):
    token = os.environ.get("ARENA_GITHUB_TOKEN", "")
    authenticated = re.fullmatch(r"[a-zA-Z0-9_-]+", token) is not None
    if body is not None and not authenticated:
        return None, False
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": user_agent,
    }
    if body is not None:
        headers["Content-Type"] = "application/json"
    request = Request(url, data=json.dumps(body).encode("utf-8") if body is not None else None, headers=headers)
    if authenticated:
        request.add_unredirected_header("Authorization", f"Bearer {token}")
    with urlopen(request, timeout=6) as response:
        data = response.read(MAX_BYTES + 1)
        has_next = 'rel="next"' in response.headers.get("Link", "")
    if len(data) > MAX_BYTES:
        raise ValueError("GitHub response exceeded the size limit")
    return json.loads(data), has_next


def read_github_json(url, user_agent):
    address = urlsplit(url)
    if address.scheme != "https" or address.netloc != "api.github.com":
        raise ValueError("Expected the GitHub API HTTPS endpoint")
    return _github_request(url, user_agent)


def read_github_graphql(query, variables, user_agent):
    response, _ = _github_request("https://api.github.com/graphql", user_agent,
                                  body={"query": query, "variables": variables})
    if response is None:
        return None
    if not isinstance(response, dict) or response.get("errors") or not isinstance(response.get("data"), dict):
        raise ValueError("GitHub GraphQL response was incomplete.")
    return response["data"]


def timestamp(value):
    if not isinstance(value, str):
        return None
    try:
        instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return instant if instant.tzinfo is not None else None
    except ValueError:
        return None


def load_snapshot(path):
    if path is None:
        return None
    try:
        with Path(path).open("rb") as source:
            raw = source.read(MAX_BYTES + 1)
        return json.loads(raw) if len(raw) <= MAX_BYTES else None
    except (OSError, ValueError, RecursionError):
        return None


def save_snapshot(path, value):
    if path is None or value is None:
        return
    path = Path(path)
    temp = None
    try:
        payload = json.dumps(value, separators=(",", ":")).encode("ascii")
        if len(payload) > MAX_BYTES:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.", delete=False) as out:
            temp = Path(out.name)
            out.write(payload)
            out.flush()
            os.fsync(out.fileno())
        temp.replace(path)
    except OSError:
        pass
    finally:
        if temp is not None:
            try:
                temp.unlink(missing_ok=True)
            except OSError:
                pass
