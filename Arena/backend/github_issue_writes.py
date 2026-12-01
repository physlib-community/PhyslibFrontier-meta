"""Read and change Arena-linked issues using the signed-in user's GitHub App token."""

import json
import re
from hashlib import sha256
from threading import Lock
from urllib.error import HTTPError
from urllib.request import Request, build_opener

from github_auth import NoRedirects
from github_issue_sources import REPOSITORIES


class IssueWriteError(ValueError):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


# Serialize Arena edits for each source while keeping unrelated issues independent.
_EDIT_LOCKS = tuple(Lock() for _ in range(64))
_ERRORS = {
    401: "Sign in to GitHub again to update this issue.",
    403: "GitHub denied this action. Check your repository access and the app’s Issues permission.",
    404: "GitHub could not find the issue or grant access to it.",
    409: "This issue changed. Reload it before editing.",
    412: "This issue changed. Reload it before editing.",
    422: "GitHub could not accept the submitted changes.",
    429: "GitHub is rate limiting requests. Try again later.",
}


_PROMPT_START = "<!-- physlib-arena-prompt -->"
_PROMPT_END = "<!-- /physlib-arena-prompt -->"
_PROMPT_COMMENT = re.compile(r"^<!-- physlib-arena-prompt-comment -->\r?\n(?:\r?\n)?")
_PROMPT_COMMENT_MARKER = "<!-- physlib-arena-prompt-comment -->\n\n"
_PROMPT_SECTION = re.compile(
    rf"^{re.escape(_PROMPT_START)}\r?\n## Agent prompt\r?\n\r?\n"
    rf"(?P<prompt>[\s\S]*?)\r?\n^{re.escape(_PROMPT_END)}\r?$", re.MULTILINE,
)


def agent_prompt(body):
    section = _PROMPT_SECTION.search(body)
    return section["prompt"] if section else None


def issue_description(body):
    return _PROMPT_SECTION.sub("", body).strip()


def prompt_comment_text(body):
    matched = _PROMPT_COMMENT.match(body) if isinstance(body, str) else None
    return body[matched.end():] if matched else None


def _mark_prompt_comment(body):
    if prompt_comment_text(body) is not None:
        raise IssueWriteError(400, "Enter the comment text without the Arena marker.")
    marked = _PROMPT_COMMENT_MARKER + body
    if len(marked) > 65536:
        raise IssueWriteError(400, "Shorten the prompt comment.")
    return marked


def _set_agent_prompt(body, prompt):
    if not prompt.strip() or _PROMPT_START in prompt or _PROMPT_END in prompt:
        raise IssueWriteError(400, "Enter an agent prompt.")
    section = _PROMPT_SECTION.search(body)
    if section:
        start, end = section.span("prompt")
        return body[:start] + prompt.strip() + body[end:]
    if _PROMPT_START in body or _PROMPT_END in body:
        raise IssueWriteError(409, "The agent prompt markers on GitHub are incomplete.")
    separator = "\n\n" if body else ""
    return f"{body}{separator}{_PROMPT_START}\n## Agent prompt\n\n{prompt.strip()}\n{_PROMPT_END}"


def _request(method, url, token, data=None, headers=None):
    if not isinstance(token, str) or not re.fullmatch(r'ghu_[A-Za-z0-9_-]{1,508}', token):
        raise IssueWriteError(401, "Sign in with the Arena GitHub App to update this issue.")
    req = Request(url, method=method, data=json.dumps(data).encode() if data is not None else None,
                  headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json",
                           "Accept": "application/vnd.github+json", "User-Agent": "Physlib-Arena",
                           **(headers or {})})
    try:
        with build_opener(NoRedirects()).open(req, timeout=12) as response:
            if response.status == 204:
                return {}, None
            raw = response.read(1_048_577)
            if len(raw) > 1_048_576:
                raise ValueError
            result = json.loads(raw)
            if not isinstance(result, dict):
                raise ValueError
            return result, response.headers.get("ETag")
    except HTTPError as error:
        status = error.code if error.code in _ERRORS else 502
        error.close()
        raise IssueWriteError(status, _ERRORS.get(status, "GitHub could not complete the request.")) from None
    except (OSError, ValueError):
        raise IssueWriteError(502, "The GitHub response could not be verified. Check the issue before retrying.") from None


def _target(source_id):
    match = re.fullmatch(r'(issue|website-issue)-([1-9][0-9]{0,9})', source_id) if isinstance(source_id, str) else None
    if not match:
        raise IssueWriteError(400, "Choose a GitHub issue linked to the Arena.")
    prefix, number = match.groups()
    path = f'{REPOSITORIES[prefix]}/issues/{number}'
    return f'https://api.github.com/repos/{path}', f'https://github.com/{path}'


def _issue(source_id, token):
    api, url = _target(source_id)
    data, etag = _request("GET", api, token)
    if data.get("html_url", "").lower() != url.lower() or "pull_request" in data:
        raise IssueWriteError(404, "This source is no longer a linked GitHub issue.")
    return {"title": data["title"], "body": data.get("body") or "", "url": url}, etag


def read_issue(source_id, token):
    return _issue(source_id, token)[0]


def write_issue(source_id, action, payload, token):
    api, url = _target(source_id)
    if not isinstance(payload, dict) or action not in ("comment", "edit", "edit-prompt", "edit-comment", "delete-comment", "create-follow-up"):
        raise IssueWriteError(400, "Choose a supported GitHub issue action.")
    body = payload.get("body")
    if action != "delete-comment" and (not isinstance(body, str) or len(body) > 65536):
        raise IssueWriteError(400, "Enter an issue body or comment of at most 65,536 characters.")
    if action == "create-follow-up":
        title = payload.get("title")
        if not isinstance(title, str) or not title.strip() or len(title) > 160:
            raise IssueWriteError(400, "Enter a follow-up issue title of at most 160 characters.")
        if not body.strip():
            raise IssueWriteError(400, "Describe the follow-up task.")
        comment_id = payload.get("comment_id")
        if type(comment_id) is not int or not 0 < comment_id < 10**20:
            raise IssueWriteError(400, "Choose a valid GitHub issue comment.")
        read_issue(source_id, token)
        issues_api = api.rsplit("/", 1)[0]
        comment, _ = _request("GET", f"{issues_api}/comments/{comment_id}", token)
        if comment.get("issue_url", "").casefold() != api.casefold():
            raise IssueWriteError(404, "That GitHub comment is not on this issue.")
        body = f"{body.rstrip()}\n\nFollow-up to {url}#issuecomment-{comment_id}"
        if len(body) > 65536:
            raise IssueWriteError(400, "Shorten the follow-up issue description.")
        created, _ = _request("POST", issues_api, token, {"title": title.strip(), "body": body})
        number = created.get("number")
        if type(number) is not int or number < 1:
            raise IssueWriteError(502, "GitHub returned an incomplete receipt. Check the repository before submitting again.")
        return {"number": number, "url": f"{url.rsplit('/', 1)[0]}/{number}"}
    if action in ("edit-comment", "delete-comment"):
        comment_id = payload.get("comment_id")
        if type(comment_id) is not int or not 0 < comment_id < 10**20:
            raise IssueWriteError(400, "Choose a valid GitHub issue comment.")
        if action == "edit-comment" and not body.strip():
            raise IssueWriteError(400, "Enter a comment.")
        comment_api = f"{api.rsplit('/', 1)[0]}/comments/{comment_id}"
        profile, _ = _request("GET", "https://api.github.com/user", token)
        with _EDIT_LOCKS[sha256(f"{source_id}/{comment_id}".encode()).digest()[0] % len(_EDIT_LOCKS)]:
            current, etag = _request("GET", comment_api, token)
            if current.get("issue_url", "").casefold() != api.casefold():
                raise IssueWriteError(404, "That GitHub comment is not on this issue.")
            user_id = profile.get("id")
            if type(user_id) is not int or user_id != (current.get("user") or {}).get("id"):
                raise IssueWriteError(403, "You can only change your own comments from Arena.")
            if action == "edit-comment" and payload.get("expected_body") != current.get("body"):
                raise IssueWriteError(409, "This comment changed. Reload it before editing.")
            headers = {"If-Match": etag} if etag and not etag.startswith("W/") else {}
            if action == "edit-comment":
                if prompt_comment_text(current.get("body")) is not None:
                    body = _mark_prompt_comment(body)
                _request("PATCH", comment_api, token, {"body": body}, headers)
            else:
                _request("DELETE", comment_api, token, headers=headers)
        return {"url": f"{url}#issuecomment-{comment_id}", "id": comment_id}
    if action == "comment":
        if not body.strip():
            raise IssueWriteError(400, "Enter a comment.")
        target = payload.get("target", "issue")
        if target not in ("issue", "prompt"):
            raise IssueWriteError(400, "Choose the issue or the prompt as the comment target.")
        if target == "prompt":
            body = _mark_prompt_comment(body)
        read_issue(source_id, token)
        result, _ = _request("POST", api + "/comments", token, {"body": body})
        comment_id = result.get("id")
        if type(comment_id) is not int or comment_id <= 0:
            raise IssueWriteError(502, "GitHub returned an incomplete receipt. Check the issue before retrying.")
        return {"url": f"{url}#issuecomment-{comment_id}", "id": comment_id}
    with _EDIT_LOCKS[sha256(source_id.encode()).digest()[0] % len(_EDIT_LOCKS)]:
        current, etag = _issue(source_id, token)
        if payload.get("expected_body") != current["body"]:
            raise IssueWriteError(409, _ERRORS[409])
        if action == "edit-prompt":
            title = current["title"]
            body = _set_agent_prompt(current["body"], body)
            if len(body) > 65536:
                raise IssueWriteError(400, "Shorten the prompt so it fits in the GitHub issue.")
        else:
            if payload.get("expected_title") != current["title"]:
                raise IssueWriteError(409, _ERRORS[409])
            title = payload.get("title")
            if not isinstance(title, str) or not title.strip() or len(title) > 256:
                raise IssueWriteError(400, "Enter an issue title of at most 256 characters.")
        headers = {"If-Match": etag} if etag and not etag.startswith("W/") else {}
        result, _ = _request("PATCH", api, token, {"title": title, "body": body}, headers)
    return {"url": url, "title": result["title"], "body": result.get("body") or ""}
