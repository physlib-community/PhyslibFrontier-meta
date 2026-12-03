"""Read explicit steps and acceptance criteria in saved Arena roadmaps."""

import re


FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
CHECKLIST_ITEM = re.compile(r"^\s*(?:[-+*]|[0-9]+[.)])\s+\[[ xX]\]\s+\S")
NUMBERED_ITEM = re.compile(r"^[0-9]+[.)]\s+\S")
TOP_HEADING = re.compile(r"^ {0,3}#(?:[ \t]|$)")
HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.+?)\s*#*\s*$")
STEP_ITEM = re.compile(r"^(\d{1,9})[.)][ \t]+(.+)$")
DEPENDENCY_NUMBERS = r"\d{1,9}(?:\s*(?:,|–|-|\band\b)\s*\d{1,9})*"
DEPENDENCY_LINE = re.compile(rf"^\s*Depends on (?:steps? )?({DEPENDENCY_NUMBERS})\.?\s*$", re.I)
DEPENDENCY_INLINE = re.compile(rf"(?:^|\s)Depending on steps? ({DEPENDENCY_NUMBERS}),", re.I)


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


def roadmap_checkpoints(roadmap: str) -> list[dict]:
    """Read ordered work items from the Steps section or an older standalone list."""
    lines = list(_roadmap_lines(roadmap))
    headings = [(i, heading) for i, (line, fenced) in enumerate(lines)
                if not fenced and (heading := HEADING.match(line))]
    steps_heading = next(((i, heading) for i, heading in headings
                          if heading[2].casefold() == 'steps'), None)
    if steps_heading:
        start, heading = steps_heading
        end = next((i for i, other in headings if i > start and len(other[1]) <= len(heading[1])), len(lines))
        lines = lines[start + 1:end]
    elif not STEP_ITEM.match(next((line for line, fenced in lines if not fenced and line.strip()), '')):
        return []
    steps = []
    for line, fenced in lines:
        if not fenced and (item := STEP_ITEM.match(line)):
            number = int(item[1])
            if number != len(steps) + 1:
                return []
            label = item[2].strip()
            bold = re.fullmatch(r'\*\*(.+?)\*\*\s*(.*)', label)
            title, first_line = (bold[1], bold[2]) if bold else (label, '')
            steps.append({'checkpoint': number, 'title': title, 'body': [first_line], 'dependencies': []})
        elif steps:
            dependency = None if fenced else DEPENDENCY_LINE.match(line)
            if dependency:
                steps[-1]['dependencies'].append(dependency[1])
            else:
                steps[-1]['body'].append(line)
    for step in steps:
        body = '\n'.join(step.pop('body')).strip()
        inline = DEPENDENCY_INLINE.search(step['title'] + '\n' + body)
        references = step.pop('dependencies') + ([inline[1]] if inline else [])
        depends_on = set()
        for dependency in references:
            for part in re.split(r',|\band\b', dependency, flags=re.I):
                bounds = [int(number) for number in re.findall(r'\d+', part)]
                low, high = bounds[0], bounds[-1]
                if not 1 <= low <= high < step['checkpoint']:
                    return []
                depends_on.update(range(low, high + 1))
        step.update(description=body, depends_on=sorted(depends_on))
    return steps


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


def draft_problems(description: str, roadmap: str) -> list[str]:
    """What an agent's draft must fix before Arena saves it. Empty means the draft passes."""
    problems = []
    if re.match(r"\s*#", description):
        problems.append("Send the prompt as plain prose, without a heading.")
    top = [line.rstrip() for line, fenced in _roadmap_lines(roadmap) if not fenced and TOP_HEADING.match(line)]
    for heading in ("# Steps", "# Acceptance criteria"):
        if top.count(heading) != 1:
            problems.append(f"The roadmap needs exactly one top-level '{heading}' section.")
    steps = roadmap_checkpoints(roadmap) if "# Steps" in top else []
    if "# Steps" in top and not steps:
        problems.append("Under '# Steps', number the steps 1, 2, 3 in order at the start of a line, and make each "
                        "'Depends on' line name only earlier steps.")
    if "# Acceptance criteria" in top and not roadmap_acceptance_criteria(roadmap):
        problems.append("The '# Acceptance criteria' section is empty.")
    return problems
