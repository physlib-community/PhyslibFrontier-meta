"""Look a paper up on arXiv, when someone submits it.

Only arXiv's own API is contacted, at a fixed address, with an ID that has
already been checked against arXiv's ID formats.
"""

from __future__ import annotations

import re
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ElementTree

API = "https://export.arxiv.org/api/query"
ATOM = "{http://www.w3.org/2005/Atom}"
RESPONSE_LIMIT = 1_000_000
# 2101.01234 (with an optional version) or hep-th/9901001.
ID = re.compile(r"(\d{4}\.\d{4,5}|[a-z][a-z-]*(?:\.[A-Z]{2})?/\d{7})(v\d+)?")


def normalize(text: object) -> str:
    """The bare arXiv ID in what someone typed: an ID, "arXiv:ID", or an arxiv.org link."""
    if not isinstance(text, str):
        raise ValueError("Give the paper's arXiv ID, such as 2101.01234.")
    value = text.strip()
    value = re.sub(r"^(https?://)?(www\.)?(export\.)?arxiv\.org/(abs|pdf)/", "", value)
    value = re.sub(r"^arxiv:", "", value, flags=re.IGNORECASE).removesuffix(".pdf")
    match = ID.fullmatch(value)
    if not match:
        raise ValueError("That isn't an arXiv ID. Give one such as 2101.01234, or the paper's arxiv.org link.")
    return match[1]


class ArxivError(Exception):
    pass


def lookup(paper: str) -> dict:
    """Title, authors, date, abstract and latest version of a paper, from arXiv."""
    url = f"{API}?{urllib.parse.urlencode({'id_list': paper, 'max_results': 1})}"
    request = urllib.request.Request(url, headers={"User-Agent": "PhyslibArena"})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            body = response.read(RESPONSE_LIMIT + 1)
    except (urllib.error.URLError, OSError):
        raise ArxivError("arXiv couldn't be reached. Please try again in a minute.") from None
    if len(body) > RESPONSE_LIMIT:
        raise ArxivError("arXiv sent an unexpected answer.")
    try:
        feed = ElementTree.fromstring(body)
    except ElementTree.ParseError:
        raise ArxivError("arXiv sent an unexpected answer.") from None
    entry = feed.find(f"{ATOM}entry")
    entry_id = entry.findtext(f"{ATOM}id", "") if entry is not None else ""
    found = re.search(r"arxiv\.org/abs/(.+?)(v(\d+))?$", entry_id.strip())
    if entry is None or not found or found[1] != paper:
        raise ValueError(f"arXiv has no paper {paper}.")
    title = " ".join((entry.findtext(f"{ATOM}title") or "").split())
    if not title:
        raise ValueError(f"arXiv has no paper {paper}.")
    authors = [" ".join((a.findtext(f"{ATOM}name") or "").split()) for a in entry.findall(f"{ATOM}author")]
    published = entry.findtext(f"{ATOM}published") or ""
    date = re.match(r"(\d{4})-(\d{2})", published)
    return {
        "arxiv": paper,
        "title": title[:300],
        "authors": [name for name in authors if name][:200],
        "year": int(date[1]) if date else None,
        "month": int(date[2]) if date else None,
        "abstract": " ".join((entry.findtext(f"{ATOM}summary") or "").split())[:5000] or None,
        "version": f"v{found[3]}" if found[3] else None,
    }


def defaults_file(meta: dict) -> dict:
    """The paper's Papers/<id>/_defaults.json: what every link to it shares (Literature Links format)."""
    paper = meta["arxiv"]
    version = meta.get("version")
    citation = {"id": f"arXiv:{paper}", "type": "article", "title": meta["title"],
                "author": [{"literal": name} for name in meta.get("authors", [])],
                "URL": f"https://arxiv.org/abs/{paper}{version or ''}"}
    if meta.get("year"):
        citation["issued"] = {"date-parts": [[meta["year"], meta["month"]] if meta.get("month") else [meta["year"]]]}
    if meta.get("abstract"):
        citation["abstract"] = meta["abstract"]
    subject = {"type": "pdf", "uri": f"https://arxiv.org/pdf/{paper}{version or ''}",
               "identifiers": {"arxiv": paper}, "citation": citation}
    if version:
        subject["version"] = version
    # The Lean side: this project, which holds the annotations two folders up.
    return {"subject": subject, "object": {"type": "lean", "uri": "../.."}}
