"""Papers: links between arXiv papers and results in PhyslibFrontier.

Each paper has a folder in the PhyslibFrontier repository, named by its
arXiv ID ("/" in an old-style ID becomes "_"):

    Papers/<arXiv id>/_defaults.json   the paper: shared fields of every link
    Papers/<arXiv id>/links.jsonl      one annotation per line
    Papers/<arXiv id>/*.json           or one annotation per file

The files follow the Literature Links format
(https://github.com/mathlib-initiative/literature-links, docs/spec.md):
an annotation links a `subject` (a passage of the paper) to an `object`
(Lean declarations) with a `relation`. This module reads them, applies the
folder defaults as the specification says, and shapes them for the page.
It never fetches or runs anything the files name.
"""

from __future__ import annotations

import copy
import json
import re
import urllib.parse
from pathlib import Path

# New-style IDs (2101.01234) and old-style ones with "/" written as "_" (hep-th_9901001).
PAPER_ID = re.compile(r"\d{4}\.\d{4,5}|[a-z][a-z-]*(?:\.[A-Z]{2})?_\d{7}")
FILE_LIMIT = 2_000_000
ANNOTATION_LIMIT = 2_000

RELATIONS = {
    "exactMatch": "States the same result",
    "closeMatch": "Nearly the same result",
    "broadMatch": "The Lean is more general",
    "narrowMatch": "The paper is more general",
    "relatedMatch": "Related result",
    "hasPart": "States one part",
    "isCitedBy": "Cites the paper",
    "noMatch": "Not formalized (checked)",
}


def arxiv_id(folder: str) -> str:
    """The arXiv ID a folder name stands for."""
    return folder.replace("_", "/")


def folder_name(paper: str) -> str:
    return paper.replace("/", "_")


def _merge(base, patch):
    """JSON Merge Patch, keeping a null that has nothing to remove (spec: Folder defaults)."""
    if not isinstance(base, dict) or not isinstance(patch, dict):
        return copy.deepcopy(patch)
    merged = copy.deepcopy(base)
    for key, value in patch.items():
        if value is None and key in merged:
            del merged[key]
        elif key in merged:
            merged[key] = _merge(merged[key], value)
        else:
            merged[key] = copy.deepcopy(value)
    return merged


def _side(template, written, present: bool):
    """One side of an annotation over a defaults template (spec: end templates)."""
    if not isinstance(template, dict):
        return copy.deepcopy(written) if present else copy.deepcopy(template)
    if not present:
        return [copy.deepcopy(template)]
    if not isinstance(written, list):
        return _merge(template, written)  # invalid either way; kept for the error
    ends = []
    for end in written:
        if isinstance(end, dict) and "uri" not in end:
            merged = _merge({k: v for k, v in template.items() if k != "location"}, end)
            if "location" not in end and "location" in template:
                merged["location"] = copy.deepcopy(template["location"])
            ends.append(merged)
        else:
            ends.append(copy.deepcopy(end))
    return ends


def apply_defaults(defaults: dict, annotation: dict) -> dict:
    rest = {k: v for k, v in annotation.items() if k not in ("subject", "object")}
    base = {k: v for k, v in defaults.items() if k not in ("subject", "object")}
    merged = _merge(base, rest)
    for side in ("subject", "object"):
        if side in defaults or side in annotation:
            merged[side] = _side(defaults.get(side), annotation.get(side), side in annotation)
    return merged


def _read_json(path: Path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > FILE_LIMIT:
        raise ValueError(f"{path.name} isn't a readable file")
    return json.loads(path.read_text(encoding="utf-8"))


def read_paper(folder: Path) -> tuple[dict, list[dict], list[str]]:
    """The paper's defaults, its annotations with the defaults applied, and any problems."""
    problems: list[str] = []
    defaults: dict = {}
    defaults_path = folder / "_defaults.json"
    if defaults_path.exists():
        try:
            loaded = _read_json(defaults_path)
            if isinstance(loaded, dict):
                defaults = loaded
            else:
                problems.append("_defaults.json isn't a JSON object")
        except (ValueError, OSError) as error:
            problems.append(f"_defaults.json: {error}")
    annotations: list[dict] = []
    for path in sorted(folder.iterdir()):
        if path.name == "_defaults.json" or path.suffix not in (".json", ".jsonl"):
            continue
        try:
            if path.suffix == ".json":
                items = [_read_json(path)]
            else:
                if path.is_symlink() or not path.is_file() or path.stat().st_size > FILE_LIMIT:
                    raise ValueError("isn't a readable file")
                items = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        except (ValueError, OSError) as error:
            problems.append(f"{path.name}: {error}")
            continue
        for number, item in enumerate(items, 1):
            if not isinstance(item, dict):
                problems.append(f"{path.name}: item {number} isn't a JSON object")
                continue
            annotations.append(apply_defaults(defaults, item))
            if len(annotations) >= ANNOTATION_LIMIT:
                problems.append(f"Only the first {ANNOTATION_LIMIT} links are shown.")
                return defaults, annotations, problems
    return defaults, annotations, problems


# ------------------------------------------------------------ shaping for the page

def _text(value) -> str | None:
    return value if isinstance(value, str) and value.strip() else None


def _year(citation: dict) -> int | None:
    try:
        return int(citation["issued"]["date-parts"][0][0])
    except (KeyError, IndexError, TypeError, ValueError):
        return None


def _authors(citation: dict) -> list[str]:
    names = []
    for person in citation.get("author", []) if isinstance(citation.get("author"), list) else []:
        if isinstance(person, dict):
            name = person.get("literal") or " ".join(p for p in (person.get("given"), person.get("family")) if p)
            if isinstance(name, str) and name.strip():
                names.append(name.strip())
    return names


def paper_summary(folder_id: str, defaults: dict) -> dict:
    template = defaults.get("subject") if isinstance(defaults.get("subject"), dict) else {}
    citation = template.get("citation") if isinstance(template.get("citation"), dict) else {}
    paper = arxiv_id(folder_id)
    return {
        "id": folder_id,
        "arxiv": paper,
        "title": _text(citation.get("title")) or f"arXiv:{paper}",
        "authors": _authors(citation),
        "year": _year(citation),
        "abstract": _text(citation.get("abstract")),
        "version": _text(template.get("version")),
        "abs_url": f"https://arxiv.org/abs/{paper}",
        "pdf_url": f"https://arxiv.org/pdf/{paper}",
    }


def _module_path(module: str) -> str | None:
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_']*(\.[A-Za-z_][A-Za-z0-9_']*)*", module):
        return None
    return module.replace(".", "/") + ".lean"


def lean_link(end: dict, core_url: str, project: str, branch: str) -> str | None:
    """Where to read a Lean end's source, if it can be found without guessing."""
    location = end.get("location") if isinstance(end.get("location"), dict) else {}
    module = location.get("module")
    path = _module_path(module) if isinstance(module, str) else None
    if not path:
        return None
    uri = end.get("uri") if isinstance(end.get("uri"), str) else ""
    version = end.get("version") if isinstance(end.get("version"), str) and re.fullmatch(r"[A-Za-z0-9._/-]{1,100}", end["version"]) else None
    lines = location.get("lines")
    anchor = f"#{lines[0]}" if isinstance(lines, list) and lines and isinstance(lines[0], int) else ""
    # The project itself: a relative path from the paper's folder, or the Core's own address.
    if not uri.startswith(("http://", "https://")) or uri.rstrip("/").endswith("/" + project):
        rev = version or f"refs/heads/{branch}"
        return f"{core_url}plugins/gitiles/{urllib.parse.quote(project)}/+/{rev}/{path}{anchor}"
    match = re.fullmatch(r"https://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?", uri)
    if match:
        rev = version or "HEAD"
        github_anchor = f"#L{lines[0]}" if anchor else ""
        return f"https://github.com/{match[1]}/{match[2]}/blob/{rev}/{path}{github_anchor}"
    return None


def _end_view(end: dict, core_url: str, project: str, branch: str) -> dict:
    location = end.get("location") if isinstance(end.get("location"), dict) else {}
    view = {
        "type": _text(end.get("type")),
        "title": _text(end.get("title")),
        "transcription": _text(end.get("transcription")),
        "declaration": _text(location.get("declaration")),
        "module": _text(location.get("module")),
        "page": location.get("page") if isinstance(location.get("page"), int) else None,
        "label": _text(location.get("label")),
        "junk": [j for j in end.get("junk", []) if isinstance(j, str)] if isinstance(end.get("junk"), list) else [],
    }
    if end.get("type") == "lean":
        view["link"] = lean_link(end, core_url, project, branch)
    return view


def link_view(annotation: dict, core_url: str, project: str, branch: str) -> dict:
    relation = _text(annotation.get("relation"))
    sides = {side: [_end_view(e, core_url, project, branch) for e in annotation.get(side, []) if isinstance(e, dict)]
             if isinstance(annotation.get(side), list) else [] for side in ("subject", "object")}
    return {
        "subject": sides["subject"],
        "object": sides["object"],
        "relation": relation,
        "relation_text": RELATIONS.get(relation, relation) if relation else None,
        "status": _text(annotation.get("status")),
        "kind": _text(annotation.get("kind")),
        "id": _text(annotation.get("id")),
        "note": _text(annotation.get("note")),
    }
