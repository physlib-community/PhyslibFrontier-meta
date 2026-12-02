"""Read the official Physlib task inventory for the Arena prompt editor."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import re
from threading import Lock, Thread
from time import monotonic
from urllib.parse import quote, unquote, urlencode, urljoin, urlsplit
from urllib.request import Request, urlopen

from github_support import load_snapshot, save_snapshot


PHYSLIB_TOPIC_LABELS = {
    "t-classical-field-theory": "ClassicalFieldTheory",
    "t-classical-mechanics": "ClassicalMechanics",
    "t-condensed-matter": "CondensedMatter",
    "t-cosmology": "Cosmology",
    "t-electromagnetism": "Electromagnetism",
    "t-fluid-dynamics": "FluidDynamics",
    "t-mathematics": "Mathematics",
    "t-meta": "Meta",
    "t-optics": "Optics",
    "t-particles": "Particles",
    "t-qft": "QFT",
    "t-quantum-field-theory": "QFT",
    "t-classical-info-qi": "QuantumInfo",
    "t-for-mathlib-qi": "QuantumInfo",
    "t-measurements-qi": "QuantumInfo",
    "t-quantum-info": "QuantumInfo",
    "t-states-qi": "QuantumInfo",
    "t-quantum-mechanics": "QuantumMechanics",
    "t-relativity": "Relativity",
    "t-space-and-time": "SpaceAndTime",
    "t-space-time": "SpaceAndTime",
    "t-statistical-mechanics": "StatisticalMechanics",
    "t-string-theory": "StringTheory",
    "t-thermodynamics": "Thermodynamics",
    "t-units": "Units",
}
TASK_KINDS = ("issue", "todo", "documentation", "api-map")
TASK_FOLDERS = frozenset({
    "ClassicalFieldTheory", "ClassicalMechanics", "CondensedMatter", "Cosmology", "Electromagnetism",
    "FluidDynamics", "LatticeQFT", "Mathematics", "Meta", "Optics",
    "Particles", "ProbabilisticTheory", "QFT", "QuantumInfo", "QuantumMechanics", "Relativity",
    "SpaceAndTime", "StatisticalMechanics", "StringTheory", "Thermodynamics", "Units",
})
TASK_SUBJECTS = {
    "physics": (),  # Match the explicit archive code below, never a word in a title.
    "astrophysics": ("astrophysics", "astrophysical", "astronomy", "cosmology", "stellar structure",
                     "gravitational waves"),
    "condensed-matter": ("condensed matter", "solid state", "superconductivity", "superconductor",
                         "superconductors", "quantum hall", "band structure"),
    "relativity": ("relativity", "relativistic mechanics", "lorentz transformation", "lorentz group",
                   "spacetime", "space time", "black hole", "black holes", "einstein equations"),
    "phenomenology": ("phenomenology", "phenomenological", "neutrino oscillation", "neutrino oscillations",
                      "particle collider", "collider physics"),
    "high-energy-theory": ("high energy theory", "hep th", "quantum field theory", "qft", "gauge theory",
                           "classical field theory", "string theory", "string compactification", "quantum gravity"),
    "quantum-physics": ("quantum physics", "quantum mechanics", "quantum information", "quantum info",
                        "quantum optics", "quantum computing", "quantum entanglement", "quantum harmonic oscillator",
                        "schrodinger equation", "schrödinger equation"),
    "lattice-theory": ("lattice theory", "lattice gauge", "lattice qcd", "lattice field theory"),
    "mathematical-physics": ("mathematical physics", "math phys", "math ph", "geometric mechanics",
                             "symplectic geometry"),
    "nuclear-theory": ("nuclear theory", "nucl th", "nuclear physics", "nuclear structure", "nuclear matter",
                       "nucleon scattering"),
}
TASK_GOAL_TYPES = {
    "open-problems": ("open problem", "open problems"),
    "established-results": ("established result", "established results", "important result", "important results"),
    "library-merging": ("library merging", "library merge"),
}
TASKS_URL = "https://physlib.io/api/tasks"
API_MAP_URL = "https://physlib.io/api/api-map?view=articles"
REPOSITORY = "leanprover-community/physlib"
ALPHA_MAP_PREFIX = "alpha-api-map-"
MAP_SOURCE = re.compile(
    r"https://github\.com/leanprover-community/physlib/blob/[A-Za-z0-9_-]+/"
    r"((?:Physlib|PhyslibAlpha|QuantumInfo)/(?:[A-Za-z0-9_-]+/)*API-map\.md)"
)
CLAIM_MARK = re.compile(r"\[(TODO|\d+(?:\s*,\s*\d+)*)\]")
UPSTREAM_PAGE_SIZE = 100
PAGE_SIZE = 10
ASSIGNED_LIMIT = 12
REFRESH_SECONDS = 900
OFFICIAL_ISSUE = re.compile(r"https://github\.com/(leanprover-community/physlib|kernel-science/physlib-website)/issues/([1-9][0-9]*)", re.IGNORECASE)
GITHUB_LOGIN = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}(?:\[bot\])?")
CAMEL_CASE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
FACET_DELIMITERS = re.compile(r"[\W_]+")


def facet_text(text):
    return FACET_DELIMITERS.sub(" ", CAMEL_CASE.sub(" ", text).casefold()).strip()


def facet_labels(task, key):
    values = task.get(key)
    return [facet_text(value) for value in values if isinstance(value, str)] if isinstance(values, list) else []


def match_subjects(texts):
    padded = [f" {text} " for text in texts]
    return [slug for slug, phrases in TASK_SUBJECTS.items()
            if any(f" {phrase} " in text for text in padded for phrase in phrases)]


def with_task_facets(task):
    labels = facet_labels(task, "labels")
    subfield = task.get("subfield")
    source = urlsplit(task["url"])
    file_path = unquote(source.path).partition("/blob/")[2].partition("/")[2]
    folders = {PHYSLIB_TOPIC_LABELS.get(label.replace(" ", "-")) for label in labels}
    if source.netloc == "github.com" and source.path.startswith(f"/{REPOSITORY}/blob/"):
        library, _, path = file_path.partition("/")
        folder, slash, _ = path.partition("/")
        if library == "QuantumInfo":
            folders.add(library)
        elif library in {"Physlib", "PhyslibAlpha"} and slash:
            folders.add(folder)
    metadata = [*labels, facet_text(file_path)]
    if isinstance(subfield, str):
        metadata.append(facet_text(subfield))
    subjects = (match_subjects(facet_labels(task, "subjects"))
                or match_subjects(metadata) or match_subjects([facet_text(task["title"])]))

    archive_labels = [subfield]
    for key in ("subjects", "labels"):
        if isinstance(task.get(key), list):
            archive_labels.extend(task[key])
    if any(isinstance(label, str) and re.fullmatch(r"physics(?:\.[a-z-]+)?", label.strip(), re.I)
           for label in archive_labels):
        subjects.append("physics")

    # Classify goal types from explicit labels supplied by the source.
    goal_labels = {re.sub(r"^(?:goal type|goal|type) ", "", label)
                   for label in (*labels, *facet_labels(task, "goal_types"))}
    goal_types = [slug for slug, labels in TASK_GOAL_TYPES.items() if goal_labels.intersection(labels)]
    return dict(task, subjects=subjects, goal_types=goal_types, folders=sorted(TASK_FOLDERS.intersection(folders)))


def task_record(row):
    fields = ("id", "title", "summary", "source", "url", "repository")
    if not isinstance(row, dict) or not all(isinstance(row.get(key), str) for key in fields):
        return None
    kinds = row.get("kinds")
    if not isinstance(kinds, list) or not kinds or not all(kind in TASK_KINDS for kind in kinds):
        return None
    url = urlsplit(urljoin(TASKS_URL, row["url"]))
    if url.scheme != "https" or url.netloc not in ("github.com", "physlib.io"):
        return None
    record = {key: row[key] for key in fields}
    record.update(url=url.geturl(), kinds=kinds)
    for key in ("subfield", "assignees", "labels", "unreviewed", "subjects", "goal_types"):
        if key in row:
            record[key] = row[key]
    return record


def fetch_page(offset):
    query = urlencode({"limit": UPSTREAM_PAGE_SIZE, "offset": offset})
    request = Request(f"{TASKS_URL}?{query}", headers={"Accept": "application/json", "User-Agent": "PhyslibArena-tasks"})
    with urlopen(request, timeout=8) as response:
        data = json.loads(response.read(1_000_000))
    if (not isinstance(data, dict) or not isinstance(data.get("tasks"), list) or type(data.get("total")) is not int
            or not isinstance(data.get("sources"), dict) or data.get("offset") != offset):
        raise ValueError("The Physlib task response was incomplete.")
    return data


def claim_runs(body):
    """Apply the official API-map generator's adjacent citation-run rule to the prose."""
    claims = []
    for paragraph in re.split(r"\n\s*\n", body):
        text = " ".join(line for line in paragraph.split("\n") if not line.startswith("#")).strip()
        text = re.sub(r"\{\s*\d+\s*\}", "", text)
        last_end = 0
        run = None
        for mark in CLAIM_MARK.finditer(text):
            statement = " ".join(text[last_end:mark.start()].split())
            if run is None or statement:
                run = {"done": True, "citations": [], "statement": statement}
                claims.append(run)
            if mark[1] == "TODO":
                run["done"] = False
            else:
                run["citations"].extend(map(int, mark[1].split(",")))
            last_end = mark.end()
    return claims


def section_anchor(heading):
    slug = re.sub(r"[^\w -]", "", heading.lower()).replace(" ", "-")
    return quote(slug, safe="-_")


def alpha_api_map_records(payload):
    nodes = payload.get("nodes") if isinstance(payload, dict) else None
    if payload is None or not isinstance(nodes, list) or not nodes or payload.get("repo") != REPOSITORY:
        raise ValueError("The Physlib API-map response was incomplete.")
    tasks = {}
    for article in nodes:
        try:
            path_match = MAP_SOURCE.fullmatch(article["url"])
            if not path_match or path_match[1] != article["file"]:
                raise ValueError("The API map did not identify its official source file.")
            claims = []
            for section in article["content"]:
                blocks = [(section["heading"], section["intro"]),
                          *((item["title"], item["body"]) for item in section["subsections"])]
                for heading, body in blocks:
                    claims.extend(dict(run, heading=heading, alpha=section["alpha"]) for run in claim_runs(body))
            published = article["requirements"]
        except (KeyError, TypeError) as error:
            raise ValueError("The Physlib API map did not include its claims and text.") from error
        signatures = [{key: claim[key] for key in ("done", "citations", "alpha")} for claim in claims]
        if signatures != published:
            raise ValueError("The API-map text did not match its published claims.")
        occurrences = Counter()
        for claim in claims:
            if claim["done"] is not False or claim["alpha"] is not True:
                continue
            statement, heading = claim["statement"], claim["heading"]
            anchor = section_anchor(heading)
            if not statement or not anchor:
                raise ValueError("An unfinished Alpha claim is missing its text or heading.")
            identity = (article["file"], heading, statement)
            occurrences[identity] += 1
            key = "\n".join((*identity, str(occurrences[identity])))
            task_id = ALPHA_MAP_PREFIX + sha256(key.encode("utf-8")).hexdigest()[:24]
            title = statement
            if len(statement) > 155:
                cut = statement[:152]
                title = (cut.rpartition(" ")[0] or cut) + "…"
            tasks[task_id] = {
                "id": task_id, "title": title, "summary": statement, "source": "Alpha API map",
                "url": f"{article['url']}#{anchor}", "repository": REPOSITORY, "kinds": ["api-map"],
                "subfield": f"{article['title']} · {heading}",
            }
    return tasks


def fetch_alpha_api_maps():
    request = Request(API_MAP_URL, headers={"Accept": "application/json", "User-Agent": "PhyslibArena-tasks"})
    with urlopen(request, timeout=4) as response:
        data = json.loads(response.read(3_000_000))
    return alpha_api_map_records(data)


def fetch_tasks():
    with ThreadPoolExecutor(max_workers=7) as pool:
        alpha_future = pool.submit(fetch_alpha_api_maps)
        first = fetch_page(0)
        pages = [first, *pool.map(fetch_page, range(UPSTREAM_PAGE_SIZE, first["total"], UPSTREAM_PAGE_SIZE))]
        try:
            alpha = alpha_future.result()
        except (OSError, ValueError):
            alpha = None
    if not all(page["sources"] == first["sources"] for page in pages):
        raise ValueError("Physlib task sources changed during refresh.")
    sources = dict(first["sources"], alphaApiMaps=alpha is not None)
    tasks = {}
    for page in pages:
        for row in page["tasks"]:
            if record := task_record(row):
                tasks[record["id"]] = record
    if first["total"] and not tasks:
        raise ValueError("No usable Physlib task records.")
    if alpha is not None:
        tasks.update(alpha)
    return tasks, sources


class TaskSources:
    def __init__(self, cache_path, fetch=fetch_tasks):
        self.cache_path = cache_path
        self.fetch = fetch
        cached = load_snapshot(cache_path) or {}
        self.tasks = {key: with_task_facets(task) for key, task in cached.get("tasks", {}).items()}
        self.sources = cached.get("sources", {})
        self.lock = Lock()
        self.next_refresh = 0
        self.refreshing = False
        self.stale = bool(self.tasks)
        self.error = False

    def refresh(self):
        try:
            tasks, sources = self.fetch()
            if sources.get("alphaApiMaps") is False:
                with self.lock:
                    cached_alpha = {key: row for key, row in self.tasks.items() if key.startswith(ALPHA_MAP_PREFIX)}
                tasks = {**tasks, **cached_alpha}
            tasks = {key: with_task_facets(task) for key, task in tasks.items()}
            save_snapshot(self.cache_path, {"tasks": tasks, "sources": sources})
        except (OSError, ValueError):
            with self.lock:
                self.error = True
                self.stale = bool(self.tasks)
        else:
            with self.lock:
                self.tasks, self.sources = tasks, sources
                self.error = self.stale = False
        finally:
            with self.lock:
                self.refreshing = False
                self.next_refresh = monotonic() + (30 if self.error else REFRESH_SECONDS)

    def snapshot(self, *, background=False):
        with self.lock:
            if self.refreshing or monotonic() < self.next_refresh:
                return self.tasks, self.sources, self.stale, self.error
            self.refreshing = True
            if background or self.tasks or self.error:
                self.stale = bool(self.tasks)
                Thread(target=self.refresh, daemon=True).start()
                return self.tasks, self.sources, self.stale, self.error
        self.refresh()
        with self.lock:
            return self.tasks, self.sources, self.stale, self.error

    def get(self, task_id):
        tasks, _, _, error = self.snapshot()
        return tasks.get(task_id), error

    def assigned_issues(self):
        tasks, sources, stale, error = self.snapshot(background=True)
        assigned = []
        for task in tasks.values():
            match = OFFICIAL_ISSUE.fullmatch(task["url"])
            if not match or "issue" not in task["kinds"]:
                continue
            prefix = "website-issue" if match[1].casefold() == "kernel-science/physlib-website" else "issue"
            if task["id"] != f"{prefix}-{match[2]}" or not isinstance(task.get("assignees"), list):
                continue
            assignees = list(dict.fromkeys(login for login in task["assignees"]
                                          if isinstance(login, str) and GITHUB_LOGIN.fullmatch(login)))
            if assignees:
                assigned.append({"title": task["title"], "url": task["url"], "assignees": assignees,
                                 "source_id": task["id"]})
        verified = [sources.get(source) is True for source in ("libraryIssues", "websiteIssues")]
        if all(verified) and not stale and not error:
            state = "ready"
        elif any(verified) or assigned:
            state = "stale"
        else:
            state = "unavailable" if sources or error else "loading"
        return {"github_assigned": assigned[:ASSIGNED_LIMIT], "github_assigned_total": len(assigned),
                "github_assigned_state": state}

    def search(self, query, kind, offset, *, subjects=frozenset(), goal_types=frozenset(), folders=frozenset()):
        tasks, sources, stale, error = self.snapshot()
        terms = query.casefold().split()
        matches = []
        for task in tasks.values():
            if kind and kind not in task["kinds"]:
                continue
            if subjects and subjects.isdisjoint(task["subjects"]):
                continue
            if goal_types and goal_types.isdisjoint(task["goal_types"]):
                continue
            if folders and folders.isdisjoint(task["folders"]):
                continue
            if terms:
                searchable = " ".join(str(task.get(key, "")) for key in (
                    "title", "summary", "source", "repository", "subfield", "labels", "url",
                )).casefold()
                if not all(term in searchable for term in terms):
                    continue
            matches.append(task)
        end = offset + PAGE_SIZE
        return {"tasks": matches[offset:end], "total": len(matches), "nextOffset": end if end < len(matches) else None,
                "sources": sources, "stale": stale, "error": error}
