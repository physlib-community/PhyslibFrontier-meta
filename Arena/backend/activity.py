"""Read recent public Physlib pull requests and keep the last good result."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
import threading
import time

from github_support import load_snapshot, read_github_json, save_snapshot, timestamp


REPOSITORY = "leanprover-community/physlib"
API = f"https://api.github.com/repos/{REPOSITORY}"
RECENT = "/pulls?state=all&sort=updated&direction=desc&per_page=18"
ALPHA = "/issues?state=all&labels=PhyslibAlpha&sort=updated&direction=desc&per_page=10"
LINKED_PULLS = (2193,)
MAX_FILE_LOOKUPS = 9


def _github(endpoint):
    data, _ = read_github_json(API + endpoint, "PhyslibArena-preview")
    return data


def _pull_url(number):
    return f"https://github.com/{REPOSITORY}/pull/{number}"


def _normalized_snapshot(value):
    if not isinstance(value, dict) or timestamp(value.get("checked_at")) is None:
        return None
    snapshot = {"checked_at": value["checked_at"]}
    for key in ("items", "linked"):
        rows = value.get(key)
        if not isinstance(rows, list):
            return None
        seen = set()
        records = []
        for row in rows:
            if not isinstance(row, dict):
                return None
            number, labels = row.get("number"), row.get("labels")
            if (type(number) is not int or number < 1 or number in seen or
                row.get("url") != _pull_url(number) or timestamp(row.get("date")) is None or
                row.get("state") not in ("merged", "open", "draft", "closed") or
                row.get("track") not in ("core", "alpha", "repository") or
                not all(isinstance(row.get(field), str) and row[field] for field in ("title", "author")) or
                not isinstance(labels, list) or not all(isinstance(label, str) for label in labels)):
                return None
            if key == "linked" and number not in LINKED_PULLS:
                return None
            seen.add(number)
            record = {field: row[field] for field in (
                "number", "title", "url", "author", "state", "track", "date", "labels",
            )}
            reviewers = row.get("reviewers")
            if isinstance(reviewers, list) and all(isinstance(login, str) for login in reviewers):
                record["reviewers"] = reviewers
            records.append(record)
        snapshot[key] = records
    return snapshot


def _normalize(row):
    number, title = row.get("number"), row.get("title")
    if not isinstance(number, int) or not isinstance(title, str):
        return None

    merged_at = row.get("merged_at") or (row.get("pull_request") or {}).get("merged_at")
    if merged_at:
        state = "merged"
    elif row.get("state") == "closed":
        state = "closed"
    else:
        state = "draft" if row.get("draft") else "open"

    date = merged_at or row.get("closed_at") or row.get("updated_at") or row.get("created_at")
    if not isinstance(date, str):
        return None

    labels = [
        label["name"] for label in row.get("labels", [])
        if isinstance(label, dict) and isinstance(label.get("name"), str)
    ]
    result = {
        "number": number,
        "title": title,
        "url": _pull_url(number),
        "author": (row.get("user") or {}).get("login") or "GitHub",
        "state": state,
        "track": "alpha" if "PhyslibAlpha" in labels else "repository",
        "date": date,
        "labels": labels,
    }
    # Match Physlib's PR tracker. Missing reviewer information stays unknown.
    requested_reviewers = row.get("requested_reviewers")
    if isinstance(requested_reviewers, list):
        result["reviewers"] = [
            entry["login"] for entry in requested_reviewers
            if isinstance(entry, dict) and isinstance(entry.get("login"), str) and entry["login"].strip()
        ]
    return result


def _files_track(rows):
    names = {row.get("filename") or "" for row in rows}
    names.update(row.get("previous_filename") or "" for row in rows)
    core = any(name == "Physlib.lean" or name.startswith("Physlib/") for name in names)
    alpha = any(name == "PhyslibAlpha.lean" or name.startswith("PhyslibAlpha/") for name in names)
    if core and not alpha:
        return "core"
    if alpha and not core:
        return "alpha"
    return "repository"


class ActivityFeed:
    def __init__(self, fetch=_github, clock=time.monotonic, ttl=300, *, cache_path: Path | None = None):
        self._fetch = fetch
        self._clock = clock
        self._ttl = ttl
        self._cache_path = cache_path
        self._lock = threading.Lock()
        self._refreshing = False
        self._next_refresh = 0
        self._last_attempt = float("-inf")
        self._tracks = {}
        self._value = {"items": [], "linked": [], "checked_at": None, "stale": False, "error": False}
        saved = _normalized_snapshot(load_snapshot(cache_path))
        if saved is not None:
            self._value = dict(saved, stale=True, error=False)

    def _rows(self, endpoint):
        rows = self._fetch(endpoint)
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
            raise ValueError("Unexpected GitHub response")
        return rows

    @staticmethod
    def _optional(job, default):
        try:
            return job.result()
        except (OSError, ValueError):
            return default

    def _refresh(self):
        with ThreadPoolExecutor(max_workers=4) as executor:
            recent_job = executor.submit(self._rows, RECENT)
            alpha_job = executor.submit(self._rows, ALPHA)
            linked_jobs = [executor.submit(self._fetch, f"/pulls/{number}") for number in LINKED_PULLS]
            recent = recent_job.result()
            alpha = [row for row in self._optional(alpha_job, []) if row.get("pull_request")]
            raw_linked = [row for job in linked_jobs if isinstance(row := self._optional(job, None), dict)]

            by_number = {}
            file_jobs = {}
            for raw in raw_linked + recent + alpha:
                row = _normalize(raw)
                if row is None or row["number"] in by_number:
                    continue
                number = row["number"]
                by_number[number] = row
                head = (raw.get("head") or {}).get("sha")
                key = (number, head)
                if row["track"] == "repository" and head:
                    if key in self._tracks:
                        row["track"] = self._tracks[key]
                    elif len(file_jobs) < MAX_FILE_LOOKUPS:
                        file_jobs[key] = executor.submit(self._rows, f"/pulls/{number}/files?per_page=100")

            for key, job in file_jobs.items():
                files = self._optional(job, None)
                if files is None:
                    continue
                track = _files_track(files)
                by_number[key[0]]["track"] = track
                self._tracks[key] = track
            while len(self._tracks) > 256:
                self._tracks.pop(next(iter(self._tracks)))

        items = [by_number[n] for n in (row.get("number") for row in recent + alpha) if n in by_number]
        items = list({row["number"]: row for row in items}.values())
        items.sort(key=lambda row: (row["date"], row["number"]), reverse=True)

        previous = {row["number"]: row for row in self._value["linked"]}
        previous.update({number: by_number[number] for number in LINKED_PULLS if number in by_number})
        return {
            "items": items,
            "linked": list(previous.values()),
            "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "stale": False,
            "error": False,
        }

    def _load(self):
        try:
            value = self._refresh()
        except (OSError, ValueError):
            value = dict(self._value, stale=bool(self._value["checked_at"]), error=True)
        else:
            save_snapshot(self._cache_path, _normalized_snapshot(value))
        with self._lock:
            self._value = value
            self._next_refresh = self._clock() + (min(self._ttl, 30) if value["error"] else self._ttl)
            self._refreshing = False

    def _response(self):
        return dict(self._value, refreshing=self._refreshing,
                    stale=self._value["stale"] or (self._refreshing and bool(self._value["checked_at"])))

    def get(self, *, refresh=False):
        with self._lock:
            now = self._clock()
            if self._refreshing or (now < self._next_refresh and not (refresh and now - self._last_attempt >= 60)):
                return self._response()
            self._last_attempt = now
            self._refreshing = True
            if self._value["checked_at"] or self._value["error"]:
                threading.Thread(target=self._load, daemon=True).start()
                return self._response()
        self._load()
        with self._lock:
            return self._response()
