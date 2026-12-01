"""Recent merges with library paths corroborated by Physlib's default branch."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
import re
import threading
import time
from urllib.parse import urlencode

from github_support import load_snapshot, read_github_json, save_snapshot, timestamp


REPOSITORY = "leanprover-community/physlib"
GITHUB = f"https://github.com/{REPOSITORY}"
API = "https://api.github.com"
GLOBE = "https://physlib.io/globe"
DAYS = 90
HISTORY_DAYS = 180
PAGE_SIZE = 100
MAX_PAGES = 9
LIBRARIES = (
    {"id": "core", "name": "Physlib", "path": "Physlib"},
    {"id": "alpha", "name": "PhyslibAlpha", "path": "PhyslibAlpha"},
    {"id": "quantum", "name": "QuantumInfo", "path": "QuantumInfo"},
)
SUBJECTS = {
    "t-classical-field-theory": "ClassicalFieldTheory",
    "t-classical-mechanics": "ClassicalMechanics",
    "t-condensed-matter": "CondensedMatter",
    "t-cosmology": "Cosmology",
    "t-electromagnetism": "Electromagnetism",
    "t-fluid-dynamics": "FluidDynamics",
    "t-mathematics": "Mathematics",
    "t-meta": "Meta",
    "t-optics": "Optics",
    "t-particles": "Particles",
    "t-qft": "QFT",
    "t-quantum-field-theory": "QFT",
    "t-classical-info-qi": "QuantumInfo",
    "t-for-mathlib-qi": "QuantumInfo",
    "t-measurements-qi": "QuantumInfo",
    "t-quantum-info": "QuantumInfo",
    "t-states-qi": "QuantumInfo",
    "t-quantum-mechanics": "QuantumMechanics",
    "t-relativity": "Relativity",
    "t-space-and-time": "SpaceAndTime",
    "t-space-time": "SpaceAndTime",
    "t-statistical-mechanics": "StatisticalMechanics",
    "t-string-theory": "StringTheory",
    "t-thermodynamics": "Thermodynamics",
    "t-units": "Units",
}
SUBJECT_IDS = set(SUBJECTS.values()) | {"Basic", "LatticeQFT", "Physlib", "PhyslibAlpha", "ProbabilisticTheory"}
LIBRARY_IDS = {library["id"] for library in LIBRARIES}
LIBRARY_PATHS = {library["id"]: library["path"] for library in LIBRARIES}
PR_SUFFIX = re.compile(r"\(#([1-9]\d*)\)\s*$")
COMMIT_SHA = re.compile(r"[0-9a-f]{40}")
MERGE_QUEUE_SKEW = timedelta(days=2)
NEW_FILE_LOOKUPS = 5
FILE_LOOKUP_PAGES = 2


def library_path(path, library):
    root = LIBRARY_PATHS.get(library)
    return isinstance(path, str) and root and (
        path == f"{root}.lean" or path.startswith(f"{root}/") and path.endswith(".lean")
    ) and not any(part in {"", ".", ".."} for part in path.split("/"))


def _github(endpoint, parameters):
    return read_github_json(f"{API}{endpoint}?{urlencode(parameters)}", "PhyslibArena-timeline")


def _utc_now():
    return datetime.now(timezone.utc)


def _scope(now, days=DAYS):
    first = (now - timedelta(days=days - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
    last = now.replace(microsecond=0)
    return first, last


def _utc_day(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return None
    try:
        return datetime.fromisoformat(value).replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _archive_scope(now):
    first, _ = _scope(now, HISTORY_DAYS)
    recent, _ = _scope(now)
    return first, recent - timedelta(seconds=1)


def _source(first, last):
    query = f"is:pr is:merged merged:{first.date()}..{last.date()}"
    return f"{GITHUB}/pulls?{urlencode({'q': query})}"


def _subject(pr, library):
    subjects = {
        SUBJECTS[label["name"]]
        for label in pr.get("labels", [])
        if isinstance(label, dict) and label.get("name") in SUBJECTS
    }
    if library == "quantum":
        return "QuantumInfo"
    subjects.discard("QuantumInfo")
    return next(iter(subjects)) if len(subjects) == 1 else None


class TimelineFeed:
    def __init__(self, fetch=_github, clock=time.monotonic, now=_utc_now, ttl=1800, *,
                 cache_path: Path | None = None):
        self._fetch = fetch
        self._clock = clock
        self._now = now
        self._ttl = ttl
        self._cache_path = cache_path
        self._lock = threading.Lock()
        self._refreshing = False
        self._next_refresh = 0
        first, last = _scope(self._now())
        self._value = self._result(first, last, [], None)
        archive_path = Path(cache_path).with_name("timeline-archive.json") if cache_path is not None else None
        self._archive = self._normalized_archive(load_snapshot(archive_path))
        saved = self._normalized_snapshot(load_snapshot(cache_path))
        if saved is not None:
            self._value = dict(self._with_history(saved), stale=True)

    @staticmethod
    def _result(first, last, events, checked_at, declaration_revision=None):
        return {
            "libraries": [dict(lib, url=f"{GITHUB}/commits/master/{lib['path']}") for lib in LIBRARIES],
            "events": events,
            "from": first.date().isoformat(),
            "through": last.date().isoformat(),
            "checked_at": checked_at,
            "declaration_revision": declaration_revision,
            "source": _source(first, last),
            "globe": GLOBE,
            "stale": False,
            "error": False,
        }

    def _normalized_snapshot(self, value):
        if not isinstance(value, dict):
            return None
        checked = timestamp(value.get("checked_at"))
        first = _utc_day(value.get("from"))
        if checked is None or first is None:
            return None
        recent, last = _scope(checked.astimezone(timezone.utc))
        oldest, _ = _scope(last, HISTORY_DAYS)
        if not oldest <= first <= recent or value.get("through") != last.date().isoformat():
            return None
        revision = value.get("declaration_revision")
        rows = self._normalized_events(value.get("events"), first, last, revision)
        return None if rows is None else self._result(first, last, rows, value["checked_at"], revision)

    def _normalized_archive(self, value):
        if not isinstance(value, dict) or (checked := timestamp(value.get("checked_at"))) is None:
            return None
        first, last = _archive_scope(checked.astimezone(timezone.utc))
        if value.get("from") != first.date().isoformat() or value.get("through") != last.date().isoformat():
            return None
        revision = value.get("declaration_revision")
        rows = self._normalized_events(value.get("events"), first, last, revision)
        if rows is None or any(not row["files_verified"] for row in rows):
            return None
        return self._result(first, last, rows, value["checked_at"], revision)

    @staticmethod
    def _normalized_events(rows, first, last, revision):
        if not isinstance(rows, list):
            return None
        if revision is not None and (not isinstance(revision, str) or not COMMIT_SHA.fullmatch(revision)):
            return None

        seen = set()
        events = []
        for row in rows:
            if not isinstance(row, dict):
                return None
            number, library = row.get("number"), row.get("library")
            instant, subject = timestamp(row.get("date")), row.get("subject")
            sha = row.get("commit")
            if (type(number) is not int or number < 1 or not isinstance(library, str) or
                library not in LIBRARY_IDS or instant is None or not first <= instant <= last or
                (subject is not None and (not isinstance(subject, str) or subject not in SUBJECT_IDS)) or
                row.get("url") != f"{GITHUB}/pull/{number}" or row.get("kind") != "merge" or
                not isinstance(sha, str) or not COMMIT_SHA.fullmatch(sha) or
                not all(isinstance(row.get(field), str) and row[field] for field in ("title", "author"))):
                return None
            event_id = f"pr-{number}-{library}"
            if row.get("id") != event_id or event_id in seen:
                return None
            files = row.get("files", [])
            declarations = row.get("declarations", {})
            files_verified = row.get("files_verified", False)
            if (not isinstance(files, list) or not all(library_path(path, library) for path in files) or
                type(files_verified) is not bool or not isinstance(declarations, dict) or
                (not files_verified and (files or declarations)) or (declarations and revision is None)):
                return None
            file_set = set(files)
            if any(path not in file_set or not isinstance(names, list) or
                   not all(isinstance(name, str) and name and name == name.strip() for name in names)
                   for path, names in declarations.items()):
                return None
            seen.add(event_id)
            events.append({field: row[field] for field in (
                "id", "number", "library", "date", "title", "url", "author", "kind", "commit",
            )} | {"subject": subject, "files": sorted(file_set), "files_verified": files_verified,
                  "declarations": {path: sorted(set(names)) for path, names in declarations.items()}})
        return events

    def _with_history(self, recent):
        last = timestamp(recent["checked_at"]).astimezone(timezone.utc)
        first = _utc_day(recent["from"])
        oldest, _ = _scope(last, HISTORY_DAYS)
        revision = recent["declaration_revision"]
        events = {row["id"]: row for row in recent["events"]}
        for source in (self._value, self._archive):
            if source is None or not source["checked_at"]:
                continue
            candidate = max(oldest, _utc_day(source["from"]))
            if candidate >= first or _utc_day(source["through"]) < first - timedelta(days=1):
                continue
            source_revision = source["declaration_revision"]
            revision = revision or source_revision
            for row in source["events"]:
                if candidate <= timestamp(row["date"]) < first:
                    events.setdefault(row["id"], row if source_revision == revision else dict(row, declarations={}))
            first = candidate
        ordered = sorted(events.values(), key=lambda row: (row["date"], row["id"]))
        return self._result(first, last, ordered, recent["checked_at"], revision)

    def _pages(self, endpoint, parameters, *, search=False):
        rows = []
        for page in range(1, MAX_PAGES + 1):
            response, has_next = self._fetch(endpoint, dict(parameters, per_page=PAGE_SIZE, page=page))
            if search:
                if not isinstance(response, dict) or response.get("incomplete_results") is not False:
                    raise ValueError("GitHub did not complete its merged-PR search")
                response = response.get("items")
            if not isinstance(response, list) or any(not isinstance(row, dict) for row in response):
                raise ValueError("Unexpected GitHub response")
            rows.extend(response)
            if not has_next:
                return rows
        raise ValueError("GitHub pagination exceeded the timeline window's page budget")

    def _search(self, first, last):
        range_query = f"{first.isoformat()}..{last.isoformat()}".replace("+00:00", "Z")
        return self._pages("/search/issues", {
            "q": f"repo:{REPOSITORY} is:pr is:merged merged:{range_query}",
            "sort": "created",
            "order": "asc",
        }, search=True)

    def _commits(self, path, first, last):
        return self._pages(f"/repos/{REPOSITORY}/commits", {
            "sha": "master",
            "path": path,
            "since": (first - MERGE_QUEUE_SKEW).isoformat(),
            "until": last.isoformat(),
        })

    def _head_files(self):
        tree, _ = self._fetch(f"/repos/{REPOSITORY}/git/trees/master", {"recursive": 1})
        if not isinstance(tree, dict) or tree.get("truncated") is not False or not isinstance(tree.get("tree"), list):
            raise ValueError("GitHub did not return a complete file tree")
        return {row["path"] for row in tree["tree"] if isinstance(row, dict) and
                row.get("type") == "blob" and isinstance(row.get("path"), str)}

    def _commit_files(self, commit):
        try:
            paths = set()
            for page in range(1, FILE_LOOKUP_PAGES + 1):
                response, has_next = self._fetch(f"/repos/{REPOSITORY}/commits/{commit}", {
                    "per_page": PAGE_SIZE, "page": page,
                })
                if not isinstance(response, dict) or response.get("sha") != commit or not isinstance(response.get("files"), list):
                    return None
                paths.update(row["filename"] for row in response["files"] if isinstance(row, dict) and
                             row.get("status") != "removed" and isinstance(row.get("filename"), str))
                if not has_next:
                    return paths
        except (OSError, ValueError):
            pass
        return None

    def _attach_paths(self, events):
        saved = {(row["id"], row["commit"]): row for row in self._value["events"] if row["files_verified"]}
        for event in events:
            previous = saved.get((event["id"], event["commit"]))
            event.update(files=previous["files"] if previous else [],
                         files_verified=previous is not None,
                         declarations=previous["declarations"] if previous else {})

        pending = list(dict.fromkeys(event["commit"] for event in reversed(events) if not event["files_verified"]))
        if not pending:
            return
        try:
            head_files = self._head_files()
        except (OSError, ValueError):
            return
        pending = pending[:NEW_FILE_LOOKUPS]
        with ThreadPoolExecutor(max_workers=3) as executor:
            found = dict(zip(pending, executor.map(self._commit_files, pending)))
        for event in events:
            paths = found.get(event["commit"])
            if event["files_verified"]:
                paths = set(event["files"])
            if paths is not None:
                files = sorted(path for path in paths & head_files if library_path(path, event["library"]))
                event.update(files=files, files_verified=True,
                             declarations={path: event["declarations"][path] for path in files if path in event["declarations"]})

    def _events(self, first, last):
        with ThreadPoolExecutor(max_workers=4) as executor:
            search = executor.submit(self._search, first, last)
            histories = [(lib, executor.submit(self._commits, lib["path"], first, last)) for lib in LIBRARIES]
            merged = {}
            for pr in search.result():
                date = (pr.get("pull_request") or {}).get("merged_at")
                merged_at = timestamp(date)
                number = pr.get("number")
                if merged_at is not None and first <= merged_at <= last and isinstance(number, int):
                    merged[number] = (pr, date, merged_at)

            events = {}
            for library, history in histories:
                for row in history.result():
                    commit = row.get("commit") or {}
                    summary = (commit.get("message") or "").partition("\n")[0]
                    reference = PR_SUFFIX.search(summary)
                    if reference is None or int(reference[1]) not in merged:
                        continue
                    number = int(reference[1])
                    pr, date, merged_at = merged[number]
                    committed_at = timestamp((commit.get("committer") or {}).get("date"))
                    if committed_at is None or abs(merged_at - committed_at) > MERGE_QUEUE_SKEW:
                        continue
                    lib_id = library["id"]
                    event_id = f"pr-{number}-{lib_id}"
                    events[event_id] = {
                        "id": event_id,
                        "number": number,
                        "library": lib_id,
                        "date": date,
                        "title": pr["title"].strip(),
                        "url": f"{GITHUB}/pull/{number}",
                        "author": (pr.get("user") or {}).get("login") or "GitHub",
                        "subject": _subject(pr, lib_id),
                        "kind": "merge",
                        "commit": row["sha"],
                    }

        return sorted(events.values(), key=lambda event: (event["date"], event["id"]))

    def fetch_archive(self):
        now = self._now().astimezone(timezone.utc).replace(microsecond=0)
        first, last = _archive_scope(now)
        return self._result(first, last, self._events(first, last), now.isoformat())

    def _refresh(self):
        first, last = _scope(self._now())
        events = self._events(first, last)
        self._attach_paths(events)
        recent = self._result(first, last, events, last.isoformat(), self._value["declaration_revision"])
        return self._with_history(recent)

    def _load(self):
        try:
            value = self._refresh()
        except (OSError, ValueError):
            value = dict(self._value, stale=bool(self._value["checked_at"]), error=True)
        else:
            save_snapshot(self._cache_path, self._normalized_snapshot(value))
        with self._lock:
            self._value = value
            self._next_refresh = self._clock() + (min(self._ttl, 30) if value["error"] else self._ttl)
            self._refreshing = False

    def _response(self):
        return dict(self._value, refreshing=self._refreshing,
                    stale=self._value["stale"] or (self._refreshing and bool(self._value["checked_at"])))

    def get(self):
        with self._lock:
            if self._refreshing or self._clock() < self._next_refresh:
                return self._response()
            self._refreshing = True
            if self._value["checked_at"] or self._value["error"]:
                threading.Thread(target=self._load, daemon=True).start()
                return self._response()
        self._load()
        with self._lock:
            return self._response()
