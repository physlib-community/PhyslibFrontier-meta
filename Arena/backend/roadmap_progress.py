"""Count explicit roadmap steps using the Arena ticket reader's list rules."""

import re


FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
CHECKLIST_ITEM = re.compile(r"^\s*(?:[-+*]|[0-9]+[.)])\s+\[[ xX]\]\s+\S")
NUMBERED_ITEM = re.compile(r"^[0-9]+[.)]\s+\S")


def roadmap_step_total(roadmap: str) -> int | None:
    """Prefer checklist items to top-level numbered items. None means no explicit steps."""
    fence = ""
    checklist = numbered = 0
    for line in re.split(r"\r?\n", roadmap):
        marker = FENCE.match(line)
        if marker:
            if not fence:
                fence = marker[1]
            elif marker[1].startswith(fence) and not marker[2].strip():
                fence = ""
            continue
        if fence:
            continue
        checklist += bool(CHECKLIST_ITEM.match(line))
        numbered += bool(NUMBERED_ITEM.match(line))
    return checklist or numbered or None
