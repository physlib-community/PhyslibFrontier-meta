"""Read Physlib Frontier changes and their review votes from the Core server.

Arena never runs or stores submitted code. Agents upload changes to the Core
server, the reviewer servers vote on them, and Arena only reads the result so
that people can judge the evidence. A change names its goal and its Arena
claim in commit-message trailers:

    Task: goal
    Goal: <goal id>
    Arena-Claim: <worker id>

Two Core servers are supported behind one interface. `gerrit:URL` reads the
Gerrit server in `Core/`. `github:OWNER/REPO` reads pull requests and commit
statuses from a GitHub repository standing in for it. Both return the same
records, so nothing else in Arena depends on which one is configured.
"""

import json
import re
from threading import Lock
from time import monotonic
from urllib.error import URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, urlopen


LABELS = ("Security-Check", "Verified", "Code-Review")
PROJECT = "PhyslibFrontier"
BRANCH = "main"
REFRESH_SECONDS = 15
TRAILER = re.compile(r"^(Goal|Task|Arena-Claim):[ \t]*(\S+)[ \t]*$", re.MULTILINE)
REPOSITORY = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9-]{0,38}/[a-zA-Z0-9_.-]+")
GOAL_FILE = re.compile(r"Goals/([^/]+)/(Evidence|ScratchPad)/[^/]+")


class CoreUnavailable(Exception):
    pass


def trailers(message):
    """The last value of each Arena trailer in a commit message."""
    return {key: value for key, value in TRAILER.findall(message or "")}


def _record(*, number, url, subject, status, sha, updated, owner, message, votes, files=(), additions=None):
    found = trailers(message)
    review = "merged" if status == "merged" else "abandoned" if status == "abandoned" else (
        "blocked" if any(votes.get(label) == -1 for label in LABELS)
        else "passed" if all(votes.get(label) == 1 for label in LABELS) else "in-review")
    return {
        "number": number, "url": url, "subject": subject, "status": status, "review": review,
        "sha": sha, "updated": updated, "owner": owner, "additions": additions,
        "goal_id": found.get("Goal"), "claim": found.get("Arena-Claim"), "task": found.get("Task"),
        "votes": {label: votes.get(label, 0) for label in LABELS},
        "evidence_files": sorted(path for path in files if GOAL_FILE.fullmatch(path)),
    }


class GerritCore:
    """Anonymous reads from the Gerrit REST API. Everything on the Core server is public."""

    kind = "gerrit"

    def __init__(self, url, *, public_url=None):
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname or parts.username:
            raise ValueError("Use gerrit:https://HOST/ for the Core server.")
        self.url = url.rstrip("/") + "/"
        self.public_url = (public_url or url).rstrip("/") + "/"

    @property
    def upload(self):
        return {"kind": self.kind, "url": self.public_url, "git": self.public_url + "a/" + PROJECT,
                "ref": f"refs/for/{BRANCH}", "branch": BRANCH}

    def _get(self, path):
        try:
            with urlopen(Request(self.url + path, headers={"Accept": "application/json"}), timeout=10) as response:
                text = response.read(8_000_000).decode()
        except (URLError, OSError, ValueError) as error:
            raise CoreUnavailable(str(error)) from None
        return json.loads(text.removeprefix(")]}'"))

    def changes(self):
        params = [("q", f"project:{PROJECT} branch:{BRANCH}"), ("n", "200"), ("o", "CURRENT_REVISION"),
                  ("o", "CURRENT_COMMIT"), ("o", "CURRENT_FILES"), ("o", "LABELS"), ("o", "DETAILED_ACCOUNTS")]
        records = []
        for change in self._get("changes/?" + urlencode(params)):
            revision = change.get("revisions", {}).get(change.get("current_revision"), {})
            votes = {}
            for label, info in change.get("labels", {}).items():
                votes[label] = -1 if "rejected" in info else 1 if "approved" in info else 0
            owner = change.get("owner", {})
            records.append(_record(
                number=change["_number"], url=f"{self.public_url}c/{PROJECT}/+/{change['_number']}",
                subject=change.get("subject", ""), status={"NEW": "open", "MERGED": "merged"}.get(change["status"], "abandoned"),
                sha=change.get("current_revision"), updated=change.get("updated", "")[:19].replace(" ", "T") + "Z",
                owner=owner.get("username") or owner.get("name"),
                message=revision.get("commit", {}).get("message", ""), votes=votes,
                additions=change.get("insertions") if type(change.get("insertions")) is int else None,
                files=[path for path in revision.get("files", {}) if path != "/COMMIT_MSG"]))
        return records


class GitHubCore:
    """Pull requests on a public GitHub repository, with the three votes as commit statuses."""

    kind = "github"

    def __init__(self, repository, *, token=None):
        if not REPOSITORY.fullmatch(repository):
            raise ValueError("Use github:OWNER/REPOSITORY for the Core repository.")
        self.repository = repository
        self.token = token

    @property
    def upload(self):
        return {"kind": self.kind, "url": f"https://github.com/{self.repository}",
                "git": f"https://github.com/{self.repository}.git", "ref": "a pull request", "branch": BRANCH}

    def _get(self, path):
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "physlib-arena"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        try:
            with urlopen(Request(f"https://api.github.com/repos/{self.repository}{path}", headers=headers),
                         timeout=10) as response:
                return json.loads(response.read(8_000_000))
        except (URLError, OSError, ValueError) as error:
            raise CoreUnavailable(str(error)) from None

    def changes(self):
        records = []
        for pull in self._get(f"/pulls?state=all&base={BRANCH}&sort=updated&direction=desc&per_page=50"):
            sha = pull["head"]["sha"]
            commit = self._get(f"/commits/{quote(sha)}")
            votes = {}
            # Statuses are newest first, so the first one seen for a label is its current vote.
            for status in self._get(f"/commits/{quote(sha)}/statuses?per_page=100"):
                if status["context"] in LABELS and status["context"] not in votes:
                    votes[status["context"]] = {"success": 1, "failure": -1, "error": -1}.get(status["state"], 0)
            files = [item["filename"] for item in self._get(f"/pulls/{pull['number']}/files?per_page=100")]
            records.append(_record(
                number=pull["number"], url=pull["html_url"], subject=pull["title"],
                status="merged" if pull.get("merged_at") else "open" if pull["state"] == "open" else "abandoned",
                sha=sha, updated=pull["updated_at"], owner=pull["user"]["login"],
                message=commit["commit"]["message"] + "\n" + (pull.get("body") or ""), votes=votes, files=files))
        return records


def open_core(specification, **options):
    kind, separator, target = specification.partition(":")
    if separator and kind == "gerrit":
        return GerritCore(target, **options)
    if separator and kind == "github":
        return GitHubCore(target, **options)
    raise ValueError("Use gerrit:URL or github:OWNER/REPOSITORY for the Frontier Core.")


class FrontierChanges:
    """A short-lived cache of the Core server's changes, indexed for Arena."""

    def __init__(self, core, *, refresh_seconds=REFRESH_SECONDS):
        self.core = core
        self.refresh_seconds = refresh_seconds
        self._lock = Lock()
        self._expires = 0
        self._changes = []
        self._available = False

    def snapshot(self):
        with self._lock:
            if monotonic() >= self._expires:
                try:
                    self._changes, self._available = self.core.changes(), True
                except CoreUnavailable:
                    # Keep the last successful read so a Core outage doesn't erase the record.
                    self._available = False
                self._expires = monotonic() + self.refresh_seconds
            return list(self._changes), self._available

    def refresh(self):
        with self._lock:
            self._expires = 0
        return self.snapshot()

    def by_claim(self):
        """The most recently updated change for each Arena claim."""
        latest = {}
        for change in self.snapshot()[0]:
            claim = change["claim"]
            if claim and (claim not in latest or change["updated"] > latest[claim]["updated"]):
                latest[claim] = change
        return latest

    def feed(self):
        changes, available = self.snapshot()
        return {"core": {**self.core.upload, "available": available, "labels": list(LABELS)}, "changes": changes}
