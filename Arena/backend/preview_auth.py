"""Sign in as a test person, for a preview on this computer only.

The public Arena signs people in with GitHub. A local preview has no GitHub
client, so the pages that need an account (the profile, the approval queue,
moderator edits) could not be seen. `--preview-sign-in` replaces the GitHub
step with a page that lists a few test people. Everything after that step is
the same code the public Arena runs.

Never use this on a public server: anyone who can reach it can be anyone.
The server refuses the option together with `--public-origin`, and the chooser
answers only requests addressed to this computer.
"""

from html import escape
from http.cookies import SimpleCookie
import secrets
from urllib.parse import quote

from github_auth import AuthError, GithubUser, cookie_token

SESSION_COOKIE = "physlib_arena_preview_session"
RETURN_HASH_LIMIT = 400

# (account ID, login, what the person can do)
PEOPLE = (
    ("9001", "preview-proposer", "Contributor. Propose a goal, comment and upvote."),
    ("9002", "preview-voter", "Contributor. A second account for the second upvote."),
    ("9003", "preview-agent-owner", "Contributor. Volunteer an agent and submit results."),
    ("9101", "preview-maintainer-one", "Maintainer. Approve drafts, edit before approval, accept results."),
    ("9102", "preview-maintainer-two", "Maintainer. A second one, since nobody approves their own work."),
)
MAINTAINER_IDS = tuple(account for account, _, role in PEOPLE if role.startswith("Maintainer"))


class PreviewAuth:
    can_write_issues = False

    def __init__(self, cookie_path="/"):
        self._cookie_path = cookie_path
        self._sessions = {}   # held in memory: restarting the preview signs everyone out

    def _cookie(self, token, seconds):
        cookie = SimpleCookie()
        cookie[SESSION_COOKIE] = token
        item = cookie[SESSION_COOKIE]
        item["path"], item["max-age"], item["httponly"], item["samesite"] = self._cookie_path, seconds, True, "Lax"
        return item.OutputString()

    def clear_flow_cookie(self):
        return None

    def retry_location(self, return_hash=""):
        return self._cookie_path + return_hash

    def start(self, return_hash=""):
        return f"{self._cookie_path}auth/preview?return={quote(return_hash[:RETURN_HASH_LIMIT], safe='')}", None

    def chooser(self, return_hash=""):
        """The page that stands in for GitHub's sign-in screen."""
        state = quote(return_hash[:RETURN_HASH_LIMIT] or "#", safe="")
        rows = "".join(
            f'<li><a href="{self._cookie_path}auth/github/callback?state={state}&amp;code={account}">'
            f"<strong>{escape(login)}</strong><span>{escape(role)}</span></a></li>"
            for account, login, role in PEOPLE)
        return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Preview sign-in · Physlib Arena</title>
<link rel="stylesheet" href="{self._cookie_path}physlib-theme.css">
<style>
  body {{ background: var(--background); color: var(--foreground); font-family: var(--font-sans, system-ui, sans-serif); }}
  main {{ max-width: 34rem; margin: 12vh auto; padding: 0 1.25rem; }}
  h1 {{ font-size: 1.25rem; margin: 0 0 .5rem; }}
  p {{ color: var(--muted); font-size: .9rem; line-height: 1.5; }}
  ul {{ list-style: none; padding: 0; margin: 1.5rem 0 0; border: 1px solid var(--border); border-radius: 8px; overflow: hidden; }}
  li + li {{ border-top: 1px solid var(--border); }}
  li a {{ display: grid; gap: .15rem; padding: .8rem 1rem; color: inherit; text-decoration: none; background: var(--surface); }}
  li a:hover, li a:focus-visible {{ background: var(--surface-secondary); }}
  li span {{ color: var(--muted); font-size: .85rem; }}
</style></head>
<body><main>
  <h1>Sign in as a test person</h1>
  <p>This preview runs on your computer and has no GitHub sign-in. Choose who to be. The public Arena shows GitHub's sign-in here; everything after it is the same.</p>
  <ul>{rows}</ul>
</main></body></html>"""

    def complete(self, cookie_header, state, code):
        person = next((item for item in PEOPLE if item[0] == code), None)
        if person is None:
            raise AuthError("Choose a test person.")
        token = secrets.token_urlsafe(32)
        self._sessions[token] = GithubUser(person[0], person[1])
        return_hash = state if state.startswith("#") and len(state) > 1 else ""
        return self._cookie_path + return_hash, self._cookie(token, 12 * 3600)

    def user(self, cookie_header):
        token = cookie_token(cookie_header, SESSION_COOKIE)
        return self._sessions.get(token) if token else None

    def issue_token(self, cookie_header):
        return None

    def logout(self, cookie_header):
        self._sessions.pop(cookie_token(cookie_header, SESSION_COOKIE), None)
        return self._cookie("", 0)
