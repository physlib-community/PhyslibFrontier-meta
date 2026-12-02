"""Read explicit steps and acceptance criteria in saved Arena roadmaps."""

import re


FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
CHECKLIST_ITEM = re.compile(r"^\s*(?:[-+*]|[0-9]+[.)])\s+\[[ xX]\]\s+\S")
NUMBERED_ITEM = re.compile(r"^[0-9]+[.)]\s+\S")
TOP_HEADING = re.compile(r"^ {0,3}#(?:[ \t]|$)")


def _roadmap_lines(roadmap: str):
    fence = ""
    for line in re.split(r"\r?\n", roadmap):
        marker = FENCE.match(line)
        if marker:
            if not fence:
                fence = marker[1]
            elif marker[1].startswith(fence) and not marker[2].strip():
                fence = ""
        yield line, bool(marker or fence)


def roadmap_step_total(roadmap: str) -> int | None:
    """Prefer checklist items to top-level numbered items. None means no explicit steps."""
    checklist = numbered = 0
    for line, fenced in _roadmap_lines(roadmap):
        if fenced:
            continue
        checklist += bool(CHECKLIST_ITEM.match(line))
        numbered += bool(NUMBERED_ITEM.match(line))
    return checklist or numbered or None


def roadmap_acceptance_criteria(roadmap: str) -> str:
    """Read the single top-level Acceptance criteria section from a generated roadmap."""
    criteria = None
    collecting = False
    for line, fenced in _roadmap_lines(roadmap):
        if not fenced and TOP_HEADING.match(line):
            collecting = line.rstrip() == "# Acceptance criteria"
            if collecting:
                if criteria is not None:
                    return ""
                criteria = []
        elif collecting:
            criteria.append(line)
    return "\n".join(criteria).strip() if criteria else ""
