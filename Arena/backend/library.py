"""The library's code, for the Library page (/api/code): what files there are, what each one holds, and its text.

Everything comes from the Core server, through the clone of main that `core.py` keeps. What a file holds is
worked out once for each version of it. When each file last changed needs the whole history, which is fetched
separately: the page works without it, and shows the last known dates when it can't be had.
"""

from __future__ import annotations

import re
import subprocess
import threading
import time

import lean_file
from core import Core, CoreError

LIBRARY = "PhyslibFrontier"          # the library's own files start with this; the rest are goals and settings
HISTORY_RETRY_SECONDS = 600
SEARCH_LIMIT = 50
GAP = re.compile(r"[\s\-–—]+")
HEADING = re.compile(r"^#\s+(.+)$", re.M)
CHANGE_ID = re.compile(r"^Change-Id: (\S+)", re.M)
SHOWN = ("title", "size", "lines", "results", "definitions")
COUNTED = ("lines", "results", "definitions", "unfinished")


def plain(text: str) -> str:
    """Text as it is searched: "Klein-Gordon" is found by "klein gordon", also across two lines."""
    return GAP.sub(" ", text.lower())


def describe(path: str, size: int, text: str | None) -> dict:
    """What one file holds. `names` are what it declares: [full name, line, kind]."""
    about = {"title": None, "size": size, "lines": None if text is None else text.count("\n") + (text[-1:] not in ("", "\n")),
             "results": 0, "definitions": 0, "unfinished": 0, "names": []}
    if text is None:
        return about
    if path.endswith(".lean"):
        return about | lean_file.summary(text)
    heading = HEADING.search(text) if path.endswith(".md") else None
    return about | {"title": heading and heading[1].strip()}


def last_changes(log: str) -> dict[str, tuple[str, int]]:
    """The newest commit that changed each file, and when, from `Core.history`."""
    changes: dict[str, tuple[str, int]] = {}
    for entry in log.split("\0")[1:]:
        head, *paths = entry.strip().split("\n")
        commit, when = head.split()
        for path in filter(None, paths):
            changes.setdefault(path, (commit, int(when)))
    return changes


class Library:
    def __init__(self, core: Core, clock=time.monotonic):
        self.core = core
        self.clock = clock
        self._lock = threading.Lock()
        self._commit: str | None = None
        self._files: dict[str, dict] = {}        # path -> what it holds
        self._words: dict[str, bytes] = {}       # path -> its text, as it is searched
        self._known: dict[tuple[str, str], tuple[dict, bytes]] = {}   # both, by path and Git's id for the contents
        self._packed: int | None = None
        # The history may take a while to fetch, so files can be read meanwhile.
        self._history_lock = threading.Lock()
        self._history: dict = {"commit": None, "changes": {}, "merged": None, "updated": None}
        self._history_failed: float | None = None

    def index(self) -> dict:
        """Every file and what it holds, and the library in numbers."""
        self._read_files()
        self._read_history()
        with self._lock:
            commit, files, packed = self._commit, self._files, self._packed
        history, listed, names = self._history, [], []
        for path, about in files.items():
            if path.startswith(LIBRARY):
                names += [[name, len(listed), line, kind] for name, line, kind in about["names"]]
            changed_by, changed = history["changes"].get(path, (None, None))
            listed.append({"path": path, **{key: about[key] for key in SHOWN}, "changed": changed, "commit": changed_by})
        lean = [about for path, about in files.items() if path.startswith(LIBRARY) and path.endswith(".lean")]
        total = {key: sum(about[key] or 0 for about in lean) for key in COUNTED}
        return {"commit": commit, "error": self.core.error, "files": listed, "names": names,
                "stats": {**total, "files": len(lean), "changes": history["merged"], "updated": history["updated"]},
                "download": {"packed": packed, "unpacked": sum(about["size"] for about in files.values())}}

    def file(self, path: str) -> dict | None:
        """One file's text, and a Lean file's blocks to read. Only for a file of the library, never another path."""
        self._read_files()
        if path not in self._files:
            return None
        try:
            size, text = self.core.contents(path)
        except OSError:           # removed a moment ago
            return None
        blocks = lean_file.blocks(text) if text is not None and path.endswith(".lean") else None
        return {"path": path, "commit": self._commit, "size": size, "text": text, "blocks": blocks}

    def search(self, words: str) -> dict:
        """The files whose text has these words together, and how many there are."""
        wanted = plain(words[:200]).strip().encode()
        if len(wanted) < 2:
            return {"paths": [], "count": 0}
        self._read_files()
        found = [path for path, text in self._words.items() if wanted in text]
        return {"paths": found[:SEARCH_LIMIT], "count": len(found)}

    def _read_files(self) -> None:
        """Bring what is known of the files up to date with main."""
        commit = self.core.commit()
        with self._lock:
            if commit is None or commit == self._commit:
                return
            try:
                commit, files = self.core.files()
            except (CoreError, OSError, subprocess.TimeoutExpired):
                return            # keep showing what there was
            known = {}
            for path, contents in files.items():
                known[path, contents] = self._known.get((path, contents)) or self._read_file(path)
            self._known = known   # what is no longer there is forgotten
            self._files = {path: about for (path, _), (about, _) in known.items()}
            self._words = {path: words for (path, _), (_, words) in known.items()}
            self._packed = self.core.packed_size()
            self._commit = commit

    def _read_file(self, path: str) -> tuple[dict, bytes]:
        try:
            size, text = self.core.contents(path)
        except OSError:
            size, text = 0, None
        return describe(path, size, text), plain(text or "").encode()

    def _read_history(self) -> None:
        """Bring the dates up to date, at most once for each commit, and not again soon after failing."""
        with self._history_lock:
            failed = self._history_failed
            if self._commit is None or self._history["commit"] == self._commit or (
                    failed is not None and self.clock() - failed < HISTORY_RETRY_SECONDS):
                return
            commit = self._commit
            try:
                log, messages = self.core.history()
            except (CoreError, OSError, subprocess.TimeoutExpired):
                self._history_failed = self.clock()
                return
            changes = last_changes(log)
            self._history_failed = None
            self._history = {"commit": commit, "changes": changes, "merged": len(set(CHANGE_ID.findall(messages))),
                             "updated": max((when for _, when in changes.values()), default=None)}
