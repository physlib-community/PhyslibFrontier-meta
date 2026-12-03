"""Public GitHub HTTPS reads."""

from datetime import datetime
import json
import os
import re
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


MAX_BYTES = 5 * 1024 * 1024


def _github_request(url, user_agent):
    token = os.environ.get("ARENA_GITHUB_TOKEN", "")
    authenticated = re.fullmatch(r"[a-zA-Z0-9_-]+", token) is not None
    request = Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": user_agent})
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


def timestamp(value):
    if not isinstance(value, str):
        return None
    try:
        instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return instant if instant.tzinfo is not None else None
    except ValueError:
        return None
