"""The review handbooks, exactly as the reviewers will use them for a task.

This loads Reviewer/app/handbooks.py, the reviewers' own code, so the pages
a writer works to can't drift from the pages its change is scored against.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

REVIEWER = Path(__file__).resolve().parent.parent.parent / "Reviewer"
_spec = importlib.util.spec_from_file_location("reviewer_handbooks", REVIEWER / "app" / "handbooks.py")
_handbooks = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_handbooks)


def for_task(code_review_cfg: dict, data: Path, works_on: str | None, log=print) -> dict[str, dict[str, str]]:
    """{handbook: {page: text}} for a change whose task has this `works_on`."""
    checkout = data / "handbook"
    _handbooks.refresh_physlib(code_review_cfg, checkout, log)
    physlib = _handbooks.physlib_pages(code_review_cfg, checkout, log)
    if not physlib and any(h.get("with_physlib") for h in code_review_cfg.get("handbook", [])):
        raise SystemExit("Couldn't download Physlib's contribution handbook, which the code review uses.")
    return _handbooks.for_task(code_review_cfg, REVIEWER, physlib, works_on)
