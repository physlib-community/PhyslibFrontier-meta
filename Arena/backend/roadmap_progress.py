"""Read explicit steps and acceptance criteria in saved Arena roadmaps.

Owns the roadmap format: how numbered steps, `Depends on` lines and the acceptance criteria are read
from saved Markdown, and the limits an agent's draft must meet (`draft_problems`). It is pure text
handling with no storage.

It must not know about the database, HTTP, or who is asking. public/agent-guide.md states the same
limits for agents, so change both together.
"""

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


MAX_STEP_TITLE_CHARS = 80
MAX_STEP_BODY_CHARS = 400
MAX_APPROACH_CHARS = 1200
MAX_CRITERIA_CHARS = 600
MIN_PROMPT_CHARS = 120
STEP_RANGE = (1, 12)
# An open problem starts with at most three checks, one per approach. A maintainer adds more as these are settled.
OPEN_PROBLEM_STEP_RANGE = (1, 3)
MAX_STEP_SENTENCES = 3
MAX_CRITERIA_SENTENCES = 3
SENTENCE_END = re.compile(r"[.!?](?=\s+[A-Z(]|\s*$)")
ROADMAP_HEADINGS = ["# Approach", "# Steps", "# Acceptance criteria"]


def _section(roadmap: str, heading: str) -> str:
    lines, collecting = [], False
    for line, fenced in _roadmap_lines(roadmap):
        if not fenced and HEADING.match(line):
            collecting = line.rstrip() == heading
        elif collecting:
            lines.append(line)
    return "\n".join(lines).strip()


def draft_problems(description: str, roadmap: str, goal_type: str | None = None) -> list[str]:
    """What an agent's draft must fix before Arena saves it. Empty means the draft passes.

    The limits here are the ones public/agent-guide.md states under "Write the draft". Change both together.
    """
    problems = []
    prompt = description.strip()
    # The prompt is the physics question as a person would ask it. Plans, files and Lean belong in the roadmap.
    if len(prompt) < MIN_PROMPT_CHARS:
        problems.append(f"The prompt is too short to stand alone. Write two to four sentences, at least "
                        f"{MIN_PROMPT_CHARS} characters.")
    if "\n" in prompt or re.match(r"\s*(#|[-*] |\d+[.)] )", prompt):
        problems.append("Send the prompt as one paragraph of plain prose: no heading, list or line break.")
    if re.search(r"`|\.lean\b|\bGoals/|\bsorry\b|\bcheckpoints?\b|\broadmap\b", prompt, re.IGNORECASE):
        problems.append("Write the prompt as a physics question a person would ask. Move file names, Lean code "
                        "and checkpoints to the roadmap.")
    if re.search(r"(^|[.!?]\s+)(Question|Scope|Assumptions?|Deliverables?|Context|Task|Goal)\s*:", prompt, re.IGNORECASE):
        problems.append("Write the prompt as ordinary sentences, without labels such as 'Scope:' or 'Deliverable:'.")
    if any(fenced for _, fenced in _roadmap_lines(roadmap)):
        problems.append("Write the roadmap without fenced code blocks.")
    headings = [line.rstrip() for line, fenced in _roadmap_lines(roadmap) if not fenced and HEADING.match(line)]
    shaped = headings == ROADMAP_HEADINGS and roadmap.lstrip().startswith("# Approach")
    if not shaped:
        problems.append("The roadmap has exactly three headings, in this order and with nothing before the first: "
                        "'# Approach', '# Steps', '# Acceptance criteria'. Use no other heading.")
    if re.search(r"goal-[0-9a-f]{32}|\bGoals/|\.lean\b", roadmap):
        problems.append("Write the roadmap as physics steps, without file names or the goal's identifier. "
                        "The agent that takes a step is told where its Lean files go.")
    if not shaped:
        return problems
    approach = _section(roadmap, "# Approach")
    if not approach or len(approach) > MAX_APPROACH_CHARS or re.search(r"\n\s*\n|^\s*([-*] |\d+[.)] )", approach, re.M):
        problems.append(f"'# Approach' is one paragraph of at most {MAX_APPROACH_CHARS} characters, with no list or "
                        f"blank line. Yours has {len(approach)} characters.")
    steps = roadmap_checkpoints(roadmap)
    if not steps:
        problems.append("Under '# Steps', number the steps 1, 2, 3 in order at the start of a line, and make each "
                        "'Depends on' line name only earlier steps.")
    elif goal_type == "open-problems":
        low, high = OPEN_PROBLEM_STEP_RANGE
        if not low <= len(steps) <= high:
            problems.append(f"An open problem starts with {low} to {high} checks, one per approach. Yours has "
                            f"{len(steps)}. A maintainer adds more as these are settled.")
        if any(step["depends_on"] for step in steps):
            problems.append("Write each check of an open problem so it stands alone, with no 'Depends on' line.")
    elif not STEP_RANGE[0] <= len(steps) <= STEP_RANGE[1]:
        problems.append(f"Write {STEP_RANGE[0]} to {STEP_RANGE[1]} steps. Yours has {len(steps)}.")
    # A step's first line is its title, shown as the checkpoint's name in Status. The detail goes underneath.
    for step in steps:
        number, title, body = step["checkpoint"], step["title"], step["description"]
        if len(title) > MAX_STEP_TITLE_CHARS or "`" in title or "**" in title or title.endswith("."):
            problems.append(f"Step {number}: start with a plain title of at most {MAX_STEP_TITLE_CHARS} characters "
                            "on its own line, with no full stop, bold or code. Put the detail on the lines below it.")
        sentences = len(SENTENCE_END.findall(body))
        if not body or len(body) > MAX_STEP_BODY_CHARS or sentences > MAX_STEP_SENTENCES or "\n\n" in body:
            problems.append(f"Step {number}: under the title, write one to {MAX_STEP_SENTENCES} sentences in one "
                            f"paragraph of at most {MAX_STEP_BODY_CHARS} characters, saying what to establish and how "
                            f"it is checked. Yours has {len(body)} characters and {sentences} sentences.")
    step_lines = [line for line, _ in _roadmap_lines(_section(roadmap, "# Steps"))]
    if any(STEP_ITEM.match(line) and step_lines[i - 1].strip() for i, line in enumerate(step_lines) if i):
        problems.append("Leave a blank line between steps.")
    criteria = roadmap_acceptance_criteria(roadmap)
    sentences = len(SENTENCE_END.findall(criteria))
    if not criteria or len(criteria) > MAX_CRITERIA_CHARS or sentences > MAX_CRITERIA_SENTENCES or "\n\n" in criteria:
        problems.append(f"'# Acceptance criteria' is one to {MAX_CRITERIA_SENTENCES} sentences in one paragraph of at "
                        f"most {MAX_CRITERIA_CHARS} characters. Yours has {len(criteria)} characters and "
                        f"{sentences} sentences.")
    return problems
