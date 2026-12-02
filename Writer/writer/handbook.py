"""The contribution handbook pages, exactly as the reviewers see them.

Physlib's handbook (a sparse checkout, refreshed daily), with the pages in
Reviewer/Code-Review/handbook laid over it: a local page with the same file
name replaces Physlib's, an empty one removes it, and any other is added.
"""

from __future__ import annotations

import subprocess
import time
from pathlib import Path

WRITER = Path(__file__).resolve().parent.parent
OVERRIDES = WRITER.parent / "Reviewer" / "Code-Review" / "handbook"


def pages(code_review_cfg: dict, data: Path, log=print) -> dict[str, str]:
    checkout = data / "handbook"
    folder = checkout / code_review_cfg["handbook_path"]
    stamp = data / "handbook.updated"
    stale = not stamp.exists() or time.time() - stamp.stat().st_mtime > code_review_cfg["handbook_refresh_hours"] * 3600
    if stale:
        try:
            if not (checkout / ".git").exists():
                subprocess.run(["git", "clone", "-q", "--depth", "1", "--filter=blob:none", "--sparse",
                                code_review_cfg["handbook_repo"], str(checkout)], check=True, capture_output=True)
            else:
                subprocess.run(["git", "-C", str(checkout), "pull", "-q", "--depth", "1"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(checkout), "sparse-checkout", "set", code_review_cfg["handbook_path"]],
                           check=True, capture_output=True)
            stamp.touch()
        except subprocess.CalledProcessError as error:
            if not folder.is_dir():
                raise SystemExit(f"Couldn't download the contribution handbook: {error.stderr.decode().strip()}")
            log("Couldn't refresh the contribution handbook; using the copy from last time.")
    result = {p.name: p.read_text() for p in sorted(folder.glob("*.md")) if p.name != "README.md"}
    for path in sorted(OVERRIDES.glob("*.md")) if OVERRIDES.is_dir() else []:
        text = path.read_text()
        if text.strip():
            result[path.name] = text
        else:
            result.pop(path.name, None)
    return result
