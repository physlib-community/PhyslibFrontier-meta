"""Enrich an Arena timeline snapshot from a local Git mirror and the published Globe."""

import argparse
from collections import defaultdict
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import unquote, urlsplit

from github_support import load_snapshot, save_snapshot
from timeline import COMMIT_SHA, LIBRARY_PATHS, TimelineFeed, library_path


REPOSITORY_LINK = "https://github.com/leanprover-community/physlib/blob/"
EMPTY_SHA = "0" * 40
NAME_PART = r"[^\W\d][\w'!?₀-₉]*"
NAME = rf"{NAME_PART}(?:\.{NAME_PART})*"
COMMAND = re.compile(rf"^\s*(namespace|section|noncomputable\s+section|mutual|end)(?:\s+({NAME}))?\s*$")
DECLARATION = re.compile(
    rf"^\s*(?:@\[[^\]\n]*\]\s*)*((?:(?:private|protected|noncomputable|unsafe|partial|public|scoped)\s+)*)"
    rf"(?:def|lemma|theorem|abbrev|opaque|axiom|constant|inductive|coinductive|structure|class|instance)\s+"
    rf"({NAME})(?=\s|[:({{\[<]|$)"
)
SPECIAL = re.compile(r'/-|--|"')
BLOCK = re.compile(r'/-|-/')
STRING = re.compile(r'"(?:\\.|[^"\\])*"', re.DOTALL)


def _without_comments_and_strings(source):
    parts = []
    offset = 0
    while match := SPECIAL.search(source, offset):
        start = match.start()
        parts.append(source[offset:start])
        offset = match.end()
        if match[0] == "/-":
            depth = 1
            while depth and (token := BLOCK.search(source, offset)):
                depth += 1 if token[0] == "/-" else -1
                offset = token.end()
            if depth:
                offset = len(source)
        elif match[0] == "--":
            offset = source.find("\n", offset)
            if offset < 0:
                offset = len(source)
        elif token := STRING.match(source, start):
            offset = token.end()
        parts.append(" " + "\n" * source[start:offset].count("\n"))
    parts.append(source[offset:])
    return "".join(parts)


def explicit_names(source):
    """Find explicit public names in ordinary Lean source commands."""
    scope = []
    names = set()
    for line in _without_comments_and_strings(source).splitlines():
        if command := COMMAND.fullmatch(line):
            keyword, name = command.groups()
            if keyword == "end":
                if scope:
                    scope.pop()
            else:
                scope.append(name if keyword == "namespace" else None)
        elif declaration := DECLARATION.match(line):
            modifiers, name = declaration.groups()
            if "private" not in modifiers.split():
                if name.startswith("_root_."):
                    names.add(name.removeprefix("_root_."))
                else:
                    names.add(".".join([*(part for part in scope if part), name]))
    return names


def _git(repo, *args, input=None):
    return subprocess.run(["git", "-C", str(repo), *args], input=input, check=True,
                          stdout=subprocess.PIPE).stdout


def _changed_blobs(repo, commits):
    changes = defaultdict(list)
    if not commits:
        return changes
    records = iter(_git(repo, "diff-tree", "--stdin", "--no-renames", "--raw", "--abbrev=40",
                        "-r", "--diff-merges=first-parent", "-z",
                        input=("\n".join(commits) + "\n").encode()).split(b"\0"))
    commit = None
    for token in records:
        if token.startswith(b":"):
            _oldmode, _newmode, before, after, _state = token.decode("ascii").split()
            path = next(records).decode("utf-8")
            if commit is not None and path.endswith(".lean"):
                changes[commit].append((path, before, after))
        elif token:
            commit = token.decode("ascii")
    return changes


def _blob_names(repo, identifiers):
    requested = sorted(set(identifiers) - {EMPTY_SHA})
    names = {EMPTY_SHA: set()}
    if not requested:
        return names
    response = _git(repo, "cat-file", "--batch", input=("\n".join(requested) + "\n").encode())
    offset = 0
    for ident in requested:
        end = response.index(b"\n", offset)
        header = response[offset:end].split()
        if len(header) != 3 or header[0].decode() != ident or header[1] != b"blob":
            raise ValueError(f"Missing Lean blob {ident} in the local mirror")
        size = int(header[2])
        names[ident] = explicit_names(response[end + 1:end + 1 + size].decode("utf-8"))
        offset = end + 2 + size
    return names


def _published_declarations(globe, revision):
    files = defaultdict(set)
    prefix = f"{REPOSITORY_LINK}{revision}/"
    pending = [globe["tree"]]
    for node in pending:
        pending.extend(node.get("children") or ())
        for declaration in node.get("decls") or ():
            href = declaration.get("href") or ""
            if declaration.get("source") not in LIBRARY_PATHS.values() or not href.startswith(prefix):
                continue
            path = unquote(urlsplit(href[len(prefix):]).path)
            files[path].add(declaration["name"])
    return files


def enrich(snapshot, globe, repo):
    revision = globe["nativeRevision"]
    if not isinstance(revision, str) or not COMMIT_SHA.fullmatch(revision):
        raise ValueError("The published Globe revision must be a full commit SHA")
    # Restrict to commits that can be compared to their parent in this local shallow mirror.
    history = _git(repo, "rev-list", "--parents", revision).decode("ascii").splitlines()
    comparable = {line.split()[0] for line in history if " " in line}
    commits = sorted({event["commit"] for event in snapshot["events"]} & comparable)
    changes = _changed_blobs(repo, commits)
    names = _blob_names(repo, (sha for rows in changes.values() for _, before, after in rows
                               for sha in (before, after)))
    published = _published_declarations(globe, revision)
    current_files = set(_git(repo, "ls-tree", "-r", "--name-only", "-z", revision).decode("utf-8").split("\0"))

    events = []
    for event in snapshot["events"]:
        rows = changes.get(event["commit"], ())
        # Matching an old leaf across all touched files also catches declarations
        # moved or placed under a different namespace in the same merge.
        old_leaves = {name.rsplit(".", 1)[-1] for _, before, _ in rows for name in names[before]}
        paths = sorted({path for path, _, after in rows if after != EMPTY_SHA and path in current_files
                        and library_path(path, event["library"])})
        included = set(paths)
        declarations = {}
        for path, _, after in rows:
            if path not in included:
                continue
            added = {name for name in names[after] & published.get(path, set())
                     if name.rsplit(".", 1)[-1] not in old_leaves}
            if added:
                declarations[path] = sorted(added)
        events.append(dict(event, files=paths, declarations=declarations,
                           files_verified=event["commit"] in comparable))
    return dict(snapshot, events=events, declaration_revision=revision)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--globe", required=True, type=Path)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--snapshot", type=Path)
    source.add_argument("--archive", action="store_true", help="Fetch the older half of the 180-day timeline.")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    feed = TimelineFeed()
    snapshot = feed.fetch_archive() if args.archive else load_snapshot(args.snapshot)
    if snapshot is None:
        raise SystemExit("Could not read the timeline snapshot")
    result = enrich(snapshot, json.loads(args.globe.read_bytes()), args.repo)
    if args.archive and feed._normalized_archive(result) is None:
        raise SystemExit("The local mirror did not verify the entire archive")
    save_snapshot(args.output, result)
    if load_snapshot(args.output) != result:
        raise SystemExit("Could not write the enriched timeline snapshot")
    matched = sum(event["files_verified"] for event in result["events"])
    declared = sum(len(names) for event in result["events"] for names in event["declarations"].values())
    print(f"{matched}/{len(result['events'])} events compared; {declared} published added declarations.")


if __name__ == "__main__":
    main()
