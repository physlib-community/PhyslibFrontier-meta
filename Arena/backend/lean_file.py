"""A Lean file as blocks to read: its module docs, imports and variables, and each declaration with its
description, statement and proof, each with its lines.

It goes by the text alone; Lean is not run. A command starts in a line's first column and runs to the
next line that does, which is how the library is written. Lines are counted from 1.
"""

from __future__ import annotations

import re

RESULTS = {"theorem", "lemma"}
DEFINITIONS = {"def", "abbrev", "structure", "class", "class inductive", "inductive"}

DECLARATION = re.compile(
    r"((?:@\[[^\]]*\]\s*|(?:private|protected|noncomputable|public|partial|unsafe|scoped|local|meta|nonrec)\s+)*)"
    r"(theorem|lemma|def|abbrev|structure|class inductive|class|inductive|instance|axiom|opaque)(?=[\s:({\[]|\Z)\s*(.*)\Z",
    re.S)
NAME = re.compile(r"(?:\(priority[^)]*\)\s*)?([^\s:({\[⦃]+)")
SCOPE = re.compile(
    r"(?:@\[[^\]]*\]\s*|(?:noncomputable|public|private|meta)\s+)*(namespace|section|mutual|end)\b(?:[ \t]+(\S+))?")
IMPORT = re.compile(r"(?:public |meta |private )*import\s+(?:all\s+)?(\S+)")
NOTATION = re.compile(r"(?:(?:scoped|local)\s*(?:\[[^\]]*\])?\s*)?(?:notation|infix[lr]?|prefix|postfix|macro|syntax)\b")
# `@[simp]`, or `variable (x) in`, on a line of its own belongs to the command after it.
HELD = re.compile(r"(?:@\[[^\]]*\]\s*|(?:noncomputable|private|protected|public)\s*)+\Z|.*\sin\Z", re.S)
HELD_IN = re.compile(r"\A(?:(?:open|variable|omit|include|set_option)[^\n]*(?:\n\s[^\n]*)*?\sin\n)+")
GOES_ON = re.compile(r"\s|\||(?:deriving|termination_by|decreasing_by|where|with)\b")
TITLE = re.compile(r"^#\s+(.+)$", re.M)
SORRY = re.compile(r"\bsorry\b")
LET = re.compile(r"(?:let|have)\s")
BODY = re.compile(r"\swhere(?:\s|\Z)|\n\s*\|\s")
OPEN, CLOSE = "([{⟨⦃", ")]}⟩⦄"


def _comment_end(lines: list[str], start: int) -> int:
    """The line that the block comment starting on `start` ends on. They nest."""
    depth = 0
    for i in range(start, len(lines)):
        for mark in re.findall(r"/-|-/", lines[i]):
            depth += 1 if mark == "/-" else -1
        if depth <= 0:
            return i
    return len(lines) - 1


def _skip(text: str, i: int) -> int:
    """Where the comment or string at `i` ends, or `i` if there is none there."""
    for mark, end, after in (("/-", "-/", 2), ("--", "\n", 0), ('"', '"', 1)):
        if text.startswith(mark, i):
            found = text.find(end, i + len(mark))
            return len(text) if found < 0 else found + after
    return i


def _statement_end(text: str) -> int:
    """Where a statement ends: the first `:=`, `where` or `|` that isn't inside brackets, or in a `let`."""
    depth = lets = i = 0
    while i < len(text):
        after = _skip(text, i)
        if after > i:
            i = after
            continue
        c = text[i]
        depth += (c in OPEN) - (c in CLOSE)
        if not depth:
            if c in "lh" and LET.match(text, i) and (i == 0 or text[i - 1].isspace()):
                lets += 1
            if text.startswith(":=", i):
                if not lets:
                    return i
                lets -= 1
            if c.isspace() and BODY.match(text, i):
                return i
        i += 1
    return len(text)


def _command_end(lines: list[str], start: int) -> int:
    end = start
    while end + 1 < len(lines) and (not lines[end + 1].strip() or GOES_ON.match(lines[end + 1])):
        end += 1
        if re.match(r"\s+/-", lines[end]):
            end = _comment_end(lines, end)
    return end


def _follow_scope(scopes: list[tuple[bool, str]], word: str, name: str) -> None:
    """Open a `namespace` or `section`, or close what an `end` closes: `end A.B` closes `namespace A.B`, or A and B."""
    if word != "end":
        scopes.append((word == "namespace", name))
    elif not name:
        del scopes[-1:]
    else:
        left = len(name.split("."))
        while left > 0 and scopes:
            left -= len((scopes.pop()[1] or "x").split("."))


def _declaration(text: str, scopes: list[tuple[bool, str]], split: bool) -> dict | None:
    match = DECLARATION.match(HELD_IN.sub("", text, count=1))
    if not match:
        return None
    modifiers, kind, rest = match.groups()
    found = None if kind == "instance" and re.match(r"\s*[:({\[]", rest) else NAME.match(rest)
    name = found[1] if found else ""
    space = [scope for is_namespace, scope in scopes if is_namespace]
    full = name.removeprefix("_root_.") if name.startswith("_root_.") else ".".join([*space, name] if name else space)
    block = {"type": "declaration", "kind": kind, "name": name, "full": full, "private": "private" in modifiers}
    if split:
        cut = len(text) if kind.startswith(("structure", "class", "inductive")) else _statement_end(text)
        block |= {"statement": text[:cut].rstrip(), "body": text[cut:].strip()}
    return block


def blocks(source: str, split: bool = True) -> list[dict]:
    """The file's blocks, in order. Without `split`, a declaration's statement and proof are left out, which is
    all that listing names needs and much quicker."""
    lines = source.split("\n")
    found: list[dict] = []
    scopes: list[tuple[bool, str]] = []
    doc: tuple[str, int] | None = None   # the description waiting for its declaration, and its line
    held: list[str] = []                 # lines that belong to the command after them
    held_at = i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip() or line[0].isspace() or line.startswith("--"):
            i += 1
            continue
        if line.startswith("/-"):
            end = _comment_end(lines, i)
            text = "\n".join(lines[i:end + 1]).strip()[3:].removesuffix("-/").strip()
            if line.startswith("/-!"):
                found.append({"type": "text", "text": text, "line": i + 1, "end": end + 1})
            elif line.startswith("/--"):
                doc = (text, i + 1)
            i = end + 1
            continue
        after = _command_end(lines, i) + 1
        last = after
        while not lines[last - 1].strip():
            last -= 1
        own = "\n".join(lines[i:last])
        start = held_at if held else i
        text = "\n".join([*held, own])
        i = after
        if HELD.match(own):
            held.append(own)
            held_at = start
            continue
        held = []
        block = _command(text, scopes, doc, split)
        if block:
            first = min(doc[1], start + 1) if doc and block["type"] == "declaration" else start + 1
            found.append({**block, "line": first, "at": start + 1, "end": last})
        doc = None
    return found


def _command(text: str, scopes: list[tuple[bool, str]], doc: tuple[str, int] | None, split: bool) -> dict | None:
    """The block for one command, or None for one that isn't shown."""
    block = _declaration(text, scopes, split)
    if block:
        return {**block, "doc": doc[0] if doc else ""}
    if scope := SCOPE.match(text):
        _follow_scope(scopes, scope[1], scope[2] or "")
    elif module := IMPORT.match(text):
        return {"type": "import", "module": module[1]}
    elif text.startswith("variable"):
        return {"type": "code", "text": text}
    elif NOTATION.match(text):
        return {"type": "code", "text": (f"/-- {doc[0]} -/\n" if doc else "") + text}
    return None


def _code_only(source: str) -> str:
    """The source without its comments and strings."""
    kept, at = [], 0
    for mark in re.finditer(r'/-|--|"', source):
        if mark.start() < at:
            continue
        kept.append(source[at:mark.start()])
        if mark[0] == "/-":
            depth, at = 0, len(source)
            for edge in re.finditer(r"/-|-/", source[mark.start():]):
                depth += 1 if edge[0] == "/-" else -1
                if not depth:
                    at = mark.start() + edge.end()
                    break
        else:
            at = _skip(source, mark.start())
    return "".join([*kept, source[at:]])


def summary(source: str) -> dict:
    """What a list of files shows of this one: its title, and how much it proves and defines."""
    found = blocks(source, split=False)
    declared = [b for b in found if b["type"] == "declaration"]
    title = next((m[1] for b in found if b["type"] == "text" and (m := TITLE.search(b["text"]))), None)
    return {"title": title and title.replace("`", "").strip(),
            "results": sum(b["kind"] in RESULTS for b in declared),
            "definitions": sum(b["kind"] in DEFINITIONS for b in declared),
            "unfinished": len(SORRY.findall(_code_only(source))) if "sorry" in source else 0,
            "names": [[b["full"], b["at"], b["kind"]] for b in declared if b["name"] and not b["private"]]}
