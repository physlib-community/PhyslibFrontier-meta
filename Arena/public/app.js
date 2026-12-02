import { initGlobe } from "./globe.js?v=11";
import { previewRoadmaps } from "./preview-roadmaps.js?v=3";
import { agentGuideURL, initWorkers, workerAge, writePreparedBrief } from "./workers-ui.js?v=18";

const goalList = document.querySelector("#goal-list");
const goalReading = document.querySelector("#goal-reading");
const arenaWorkspace = document.querySelector("#arena-workspace");
const queueStages = document.querySelector("#queue-stages");
const queueCount = document.querySelector("#queue-count");
const proposal = document.querySelector("#proposal-dialog");
const proposalForm = document.querySelector("#proposal-form");
const proposalContext = document.querySelector("#proposal-context");
const proposalStatus = document.querySelector("#proposal-status");
const taskSourceSection = document.querySelector("#task-sources");
const taskSourceFilter = document.querySelector("#task-source-filter");
const goalFilters = document.querySelector("#goal-filters");
const taskSourceResults = document.querySelector("#task-source-results");
const taskSourceStatus = document.querySelector("#task-source-status");
const taskSourcePages = document.querySelector("#task-source-pages");
const taskSourcePage = document.querySelector("#task-source-page");
const status = document.querySelector("#status");
const accessDialog = document.querySelector("#access-dialog");
const accessButton = document.querySelector("#github-access");
const account = document.querySelector("#arena-account");
const accessLink = document.querySelector("#github-sign-in");

let openGoal = null;
let openSource = null;
const directionDrafts = new Map();
const issuePanels = new Map();
const dateFormat = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });
const workerStatus = { online: "Connected", working: "Working", blocked: "", "evidence-ready": "Ready for review" };
const taskKinds = { issue: "GitHub issue", todo: "Lean TODO", documentation: "Documentation", "api-map": "API map" };
const researchGoals = new Map([
  ["room-temperature-superconductor", { goal_types: ["open-problems"], subjects: ["condensed-matter"], folders: ["CondensedMatter"] }],
  ["standard-model-in-string-theory", { goal_types: ["open-problems"], subjects: ["high-energy-theory"], folders: ["Particles", "StringTheory"] }],
  ["amps-argument", { goal_types: ["established-results"], subjects: ["relativity", "high-energy-theory", "quantum-physics"], folders: ["Relativity", "QFT", "QuantumInfo"] }],
  ["null-cone-quantization", { subjects: ["relativity", "high-energy-theory"], folders: ["Relativity"] }],
  ["preview-amps", { goal_types: ["established-results"], subjects: ["relativity", "quantum-physics"], folders: ["Relativity", "QuantumInfo"] }],
  ["preview-compactification", { goal_types: ["established-results"], subjects: ["high-energy-theory", "phenomenology"], folders: ["Particles", "StringTheory"] }],
  ["preview-null-cone", { goal_types: ["established-results"], subjects: ["relativity"], folders: ["Relativity"] }],
]);
const subjectByCategory = new Map([
  ["Physics", "physics"],
  ["Condensed matter", "condensed-matter"],
  ["Cosmology", "astrophysics"],
  ["Quantum field theory", "high-energy-theory"],
  ["Quantum information", "quantum-physics"],
  ["Quantum mechanics", "quantum-physics"],
  ["Relativity", "relativity"],
]);
const filterGroups = Array.from(goalFilters.querySelectorAll(".goal-filter-group"), (group) => {
  const buttons = [...group.querySelectorAll("button[data-facet]")];
  return {
    name: buttons[0].dataset.facet,
    labels: new Map(buttons.map((button) => {
      const short = button.textContent.trim();
      return [button.value, { short, full: button.getAttribute("aria-label") || button.title || short }];
    })),
  };
});
const filters = Object.fromEntries(filterGroups.map(({ name }) => [name, new Set()]));

const subfieldAliases = new Map([...goalFilters.querySelectorAll("[data-legacy]")].map(
  (chip) => [chip.dataset.legacy, chip.value]
));
const taskSourceSubjects = new Map([...subfieldAliases].map(([legacy, code]) => [code, legacy]));
// These pairs share a topic name. Each facet must still be assigned independently.
const overlappingFolders = new Map([...goalFilters.querySelectorAll("[data-overlap-subject]")].map(
  (chip) => [chip.value, chip.dataset.overlapSubject]
));
const pipelineStatusLabels = filterGroups.find(({ name }) => name === "statuses").labels;

function goalFacets(item) {
  const known = researchGoals.get(item.id);
  const subject = subjectByCategory.get(item.category);
  const sourceId = item.source_id ?? item.id;
  return {
    goal_types: item.goal_types ?? known?.goal_types ?? [],
    subjects: (item.subjects ?? known?.subjects ?? (subject ? [subject] : [])).map((id) =>
      /^physics\.[a-z-]+$/i.test(id) ? "physics" : subfieldAliases.get(id) ?? id),
    folders: item.folders ?? known?.folders ?? (sourceId === "issue-738" ? ["ClassicalMechanics"] : []),
    statuses: [goalPipelineStatus(item)],
  };
}

function matchesGoalFilters(goal) {
  const metadata = goalFacets(goal);
  return Object.entries(filters).every(([name, selected]) =>
    !selected.size || metadata[name].some((value) => selected.has(value)));
}

function updateFilterClear() {
  const active = Object.values(filters).some((selected) => selected.size);
  for (const button of goalFilters.querySelectorAll("[data-clear-filters]")) button.hidden = !active;
}

function clearGoalFilters() {
  for (const selected of Object.values(filters)) selected.clear();
  for (const chip of goalFilters.querySelectorAll('[aria-pressed="true"]')) chip.setAttribute("aria-pressed", "false");
  updateFilterClear();
}

let goals = [];
const ticketSort = document.querySelector("#ticket-sort");
const ticketSortSummary = ticketSort.querySelector("summary");
const sortDirectionButton = document.querySelector("#ticket-sort-direction");
const sortDescriptions = {
  comments: ["Most comments first", "Fewest comments first"],
  upvotes: ["Most upvotes first", "Fewest upvotes first"],
  recent: ["Newest first", "Oldest first"],
};
let ticketSortKey = "comments";
let ascending = false;

function updateSortControls() {
  ticketSortSummary.textContent = ticketSortKey;
  ticketSortSummary.setAttribute("aria-label", `Sort tickets by ${ticketSortKey}`);
  const [descendingLabel, ascendingLabel] = sortDescriptions[ticketSortKey];
  const current = ascending ? ascendingLabel : descendingLabel;
  const next = ascending ? descendingLabel : ascendingLabel;
  sortDirectionButton.title = `${current}. Switch to ${next.toLowerCase()}.`;
  sortDirectionButton.setAttribute("aria-label", sortDirectionButton.title);
  sortDirectionButton.querySelector("svg").dataset.direction = ascending ? "up" : "down";
}

sortDirectionButton.addEventListener("click", () => {
  ascending = !ascending;
  updateSortControls();
  renderGoals();
});
ticketSort.addEventListener("click", (event) => {
  const option = event.target.closest("[data-sort]");
  if (!option) return;
  ticketSort.querySelector('[aria-current="true"]')?.removeAttribute("aria-current");
  option.setAttribute("aria-current", "true");
  ticketSortKey = option.dataset.sort;
  updateSortControls();
  ticketSort.open = false;
  ticketSortSummary.focus();
  renderGoals();
});
ticketSort.addEventListener("keydown", (event) => {
  if (event.key !== "Escape" || !ticketSort.open) return;
  event.preventDefault();
  ticketSort.open = false;
  ticketSortSummary.focus();
});
document.addEventListener("click", (event) => {
  if (ticketSort.open && !ticketSort.contains(event.target)) ticketSort.open = false;
});

function compareTickets(a, b) {
  const direction = ascending ? 1 : -1;
  if (ticketSortKey === "comments") return direction * (a.directions.length - b.directions.length);
  if (ticketSortKey === "upvotes") return direction * ((a.upvotes ?? 0) - (b.upvotes ?? 0));
  const first = Date.parse(a.created_at);
  const second = Date.parse(b.created_at);
  if (Number.isNaN(first)) return Number.isNaN(second) ? 0 : 1;
  if (Number.isNaN(second)) return -1;
  return direction * (first - second);
}

let view;
let workerUI;
let mutating = false;
let toastTimeout;
let access = { required: false, allowed: false };
let issuesModule;
let taskSources = [];
let renderedTaskSources = "";
let taskSourceOffset = 0;
let taskSourceNext = null;
let taskSourceBack = [];
let taskSourceCall = 0;
let sourceSearchTimer;
let workersByGoal = new Map();
let githubAssigned = [];
let githubSources = {};
let githubAssignmentState = "loading";
let workerFeedState = "loading";
let goalFeedState = "loading";
let goalPipelineDirty = false;
let lastQueueMarkup = "";
let editingDirection = null;
let inlineEdit = null;
let followUp = null;
let visibleSourceIds = new Set();

function sourceURL(value) {
  if (!value) return "";
  try {
    const url = new URL(value, "https://physlib.io");
    return url.protocol === "https:" ? url.href : "";
  } catch {
    return "";
  }
}

function isPreviewGoal(id) {
  return Object.hasOwn(previewRoadmaps, id);
}

function questionMeta(item, source = false) {
  const sourceId = source ? item.id : item.source_id;
  const facets = goalFacets(item);
  const linkedGoal = source && goals.find((goal) => goal.source_id === sourceId);
  const pipelineStatus = linkedGoal ? goalPipelineStatus(linkedGoal) : facets.statuses[0];
  const label = pipelineStatusLabels.get(pipelineStatus)?.short;
  const stage = label ? `<span class="filter-chip status-chip">${label}</span>` : "";
  const metadata = githubSources[sourceId];
  const count = isGithubIssue(sourceId) ? metadata?.comments : item.directions?.length;
  const paired = new Map(facets.folders.map((folder) => [overlappingFolders.get(folder), folder])
    .filter(([subject]) => subject && facets.subjects.includes(subject)));
  const tags = filterGroups.filter(({ name }) => name !== "statuses").flatMap(({ name, labels }) =>
    [...new Set(facets[name])].flatMap((value) => {
      const tag = labels.get(value);
      if (!tag || (name === "folders" && paired.has(overlappingFolders.get(value)))) return [];
      const folder = name === "subjects" && paired.get(value);
      const full = folder ? `arXiv subfield ${value} · Physlib folder ${folder}/` : tag.full;
      return tag.short === full ? `<span class="filter-chip">${escape(tag.short)}</span>` :
        `<span class="filter-chip" title="${escape(full)}"><span aria-hidden="true">${escape(tag.short)}</span><span class="question-tag-full">${escape(full)}</span></span>`;
    })
  ).join("");
  const updated = metadata?.updated_at ?? item.created_at;
  return `<div class="question-footer">${tags ? `<div class="question-tags">${tags}</div>` : ""}
    <div class="question-activity">${stage}${Number.isInteger(count) ? `<span>${count} ${count === 1 ? "comment" : "comments"}</span>` : ""}
    ${metadata?.reporter ? `<span>by ${githubProfile(metadata.reporter)}</span>` : ""}
    ${updated ? `<time datetime="${escape(updated)}" title="${escape(formatDate(updated))}">updated ${escape(workerAge(updated))}</time>` : ""}</div></div>`;
}

function updateGoalListView() {
  taskSourceResults.hidden = true;
  document.querySelector(".task-source-footer").hidden = true;
  document.querySelector("#goal-queue-empty").hidden = true;
  taskSourceStatus.hidden = false;
}

function renderTaskSources() {
  const markup = taskSources.filter((task) => !visibleSourceIds.has(task.id)).map((task) => {
    const url = sourceURL(task.url);
    const metadata = task.kinds.map((kind) => taskKinds[kind]).filter(Boolean);
    const id = escape(task.id);
    const open = task.id === openSource;
    const target = { ...task, id: task.goal_id || task.id, votes: task.votes ?? 0 };
    return `<li><article class="goal${open ? " goal-open" : ""}">
      <div class="goal-row" data-open-source="${id}"><div class="goal-vote">${voteControls(target, task.goal_id ? "goal" : "source")}</div><div class="goal-copy">
        <h3><button type="button" class="goal-title" id="source-title-${id}" data-action="expand-source" data-id="${id}"
          aria-expanded="${open}" aria-controls="source-details-${id}">${escape(task.title)}</button></h3>
        <div class="goal-meta">${url ? `<a href="${escape(url)}">${escape(task.source || metadata.join(" · "))} ↗</a>` : `<span>${escape(task.source || metadata.join(" · "))}</span>`}</div>
        ${!open && task.summary ? `<p class="goal-summary">${escape(issuePanels.get(task.id)?.payload?.issue.agent_prompt ?? task.summary)}</p>` : ""}
        ${questionMeta(task, true)}
      </div></div>
      <div class="goal-details" id="source-details-${id}" ${open ? "" : "hidden"}>${open ? `
        ${taskByline(task, true)}
        ${issueBody(task.id, "", task.summary)}
        ${issuePanel(task.id)}` : ""}
      </div></article></li>`;
  }).join("");
  if (renderedTaskSources !== markup) {
    taskSourceResults.innerHTML = markup;
    renderedTaskSources = markup;
  }
  renderSourceAuthors();
  loadOpenIssue();
}

async function loadTaskSources(offset = 0, back = []) {
  const call = ++taskSourceCall;
  const query = new URLSearchParams(new FormData(taskSourceFilter));
  query.set("kind", "issue");
  for (const [name, selected] of Object.entries(filters)) {
    if (!selected.size || name === "statuses") continue;
    const values = name === "subjects" ? [...selected].map((code) => taskSourceSubjects.get(code) ?? code) : [...selected];
    query.set(name, values.join(","));
  }
  if (!query.get("q").trim()) query.delete("q");
  query.set("offset", offset);
  taskSourceResults.setAttribute("aria-busy", "true");
  taskSourceStatus.textContent = "Loading tasks…";
  for (const button of taskSourcePages.querySelectorAll("button")) button.disabled = true;
  try {
    const feed = await request(`api/task-sources?${query}`);
    if (call !== taskSourceCall) return;
    if (feed.error && !feed.tasks.length && !feed.stale) throw new Error("Task sources are unavailable.");
    if (!feed.total && !Object.keys(feed.sources ?? {}).length) {
      setTimeout(() => { if (call === taskSourceCall) loadTaskSources(offset, back); }, 300);
      return;
    }
    taskSources = feed.tasks;
    taskSourceOffset = offset;
    taskSourceNext = feed.nextOffset;
    taskSourceBack = back;
    if (goalList.getAttribute("aria-busy") === "true") renderTaskSources();
    else renderGoals();
    taskSourceStatus.textContent = taskSources.length ? `${offset + 1}–${offset + taskSources.length} of ${feed.total} GitHub issues` : "No matching GitHub issues.";
    const size = feed.nextOffset != null ? feed.nextOffset - offset : back.length ? offset - back.at(-1) : feed.tasks.length || 1;
    taskSourcePage.textContent = `${back.length + 1} / ${Math.max(1, Math.ceil(feed.total / size))}`;
    taskSourcePages.hidden = !back.length && taskSourceNext == null;
    taskSourcePages.querySelector('[data-action="sources-previous"]').disabled = !back.length;
    taskSourcePages.querySelector('[data-action="sources-next"]').disabled = taskSourceNext == null;
  } catch {
    if (call !== taskSourceCall) return;
    taskSources = [];
    renderTaskSources();
    taskSourcePages.hidden = true;
    taskSourceStatus.innerHTML = 'Tasks could not load. <button type="button" class="text-button" data-action="retry-sources">Try again</button>';
  } finally {
    if (call === taskSourceCall) taskSourceResults.setAttribute("aria-busy", "false");
  }
}

function openDraft(sourceId, comment) {
  proposalForm.reset();
  followUp = comment ? { sourceId, commentId: comment.id } : null;
  proposal.querySelector("h2").textContent = followUp ? "Draft a follow-up issue" : "Propose a task";
  for (const field of [proposalForm.elements.goal_type, proposalForm.elements.roadmap]) {
    field.disabled = Boolean(followUp);
    field.closest("label").hidden = Boolean(followUp);
  }
  const original = proposalContext.querySelector("a");
  proposalContext.hidden = !followUp;
  proposalStatus.hidden = true;
  proposalStatus.replaceChildren();
  const submit = proposalForm.querySelector('[type="submit"]');
  submit.textContent = !followUp ? "Post task" :
    access.issue_writes && !access.issue_write_session ? "Sign in with GitHub" : "Create GitHub issue";
  submit.disabled = Boolean(followUp && !access.issue_writes);
  if (followUp) {
    const goal = goals.find((entry) => entry.source_id === sourceId);
    const field = proposalForm.elements.category;
    field.value = Array.from(field.options).some((option) => option.value === goal?.category) ? goal.category : "Physlib contribution";
    const text = (comment.prompt_text ?? comment.body).trim();
    if (text.length <= 2500) proposalForm.elements.description.value = text;
    original.href = sourceURL(comment.url);
    original.textContent = `Comment on #${sourceId.split("-").at(-1)} ↗`;
    if (!access.issue_writes) {
      proposalStatus.textContent = "Publishing is unavailable in this preview.";
      proposalStatus.hidden = false;
    }
  }
  if (!proposal.open) proposal.showModal();
}

// Activity links identify a stored record within a question. Existing #goal links
// continue to open the current question.
function activityTarget(hash = location.hash) {
  const match = /^#question\/([^/]+)\/(revision|comment)\/([^/]+)$/.exec(hash);
  if (!match) return null;
  try {
    return { goal: decodeURIComponent(match[1]), kind: match[2], target: decodeURIComponent(match[3]) };
  } catch {
    return null;
  }
}

function ticketTarget(hash = location.hash) {
  const diff = /^#history\/([^/]+)\/diff\/([1-9]\d*)\/([1-9]\d*)$/.exec(hash);
  const match = diff || /^#(roadmap|discussion|history)\/([^/]+)(?:\/(prompt|steps|[1-9]\d*))?$/.exec(hash);
  if (!match) return null;
  try {
    if (diff) return { kind: "history", goal: decodeURIComponent(diff[1]), from: Number(diff[2]), to: Number(diff[3]) };
    if (match[3] && match[1] !== "roadmap") return null;
    return { kind: match[1], goal: decodeURIComponent(match[2]), section: match[3] };
  } catch {
    return null;
  }
}

function scrollToRoadmap({ goal, section }) {
  const article = document.getElementById(`roadmap-${goal}`);
  const sectionId = ["prompt", "steps"].includes(section) ? `${section}-${goal}` : `roadmap-${goal}-part-${section}`;
  for (const link of goalReading.querySelectorAll("[data-roadmap-section]")) {
    if (link.dataset.roadmapSection === (section === "prompt" ? "prompt" : "steps")) link.setAttribute("aria-current", "location");
    else link.removeAttribute("aria-current");
  }
  const target = (section && document.getElementById(sectionId)) || article;
  target?.focus({ preventScroll: true });
  (section ? target : goalReading)?.scrollIntoView();
}

function focusTicket(id, discussion = false) {
  const target = (discussion && document.getElementById(`discussion-${id}`)) ||
    document.getElementById(`ticket-title-${id}`) || document.getElementById(`title-${id}`);
  target?.focus({ preventScroll: true });
  if (readingView() && !discussion) goalReading.scrollIntoView();
  else target?.scrollIntoView({ block: "nearest" });
}

async function loadQuestionActivity() {
  const container = document.getElementById("question-activity-records");
  try {
    const { records, has_more } = await request("api/question-activity");
    const rows = records.map((record) => {
      const revision = record.kind === "revision";
      const action = revision ? `Ticket revision ${record.target}` : record.edited ? "Edited comment" : "Discussion comment";
      const time = record.recorded_at
        ? `<time datetime="${escape(record.recorded_at)}">${escape(formatDate(record.recorded_at))}</time>` : "Date unavailable";
      const url = `#question/${encodeURIComponent(record.goal_id)}/${record.kind}/${encodeURIComponent(record.target)}`;
      return `<li><small>${escape(action)} · ${time}</small><a href="${escape(url)}">${escape(record.title)}</a>
        ${record.excerpt ? `<p>${escape(record.excerpt)}</p>` : ""}</li>`;
    });
    const expanded = container.querySelector("details")?.open;
    const extra = rows.length > 4 ? `<details ${expanded ? "open" : ""}><summary class="site-disclosure">${siteChevron()}More ticket activity</summary><ol>${rows.slice(4).join("")}</ol></details>` : "";
    container.innerHTML = rows.length ? `<ol>${rows.slice(0, 4).join("")}</ol>${extra}${has_more ? "<p>Showing the latest 20 records.</p>" : ""}`
      : '<p>No ticket revisions or discussion yet. <a href="#goals">Browse tickets</a></p>';
  } catch {
    container.innerHTML = '<p>Ticket activity could not load. <button class="text-button" type="button" data-action="retry-question-activity">Try again</button></p>';
  }
}

function scrollToActivityRecord() {
  const record = activityTarget();
  if (!record) return;
  const page = goalReading.querySelector(`[data-ticket-id="${CSS.escape(record.goal)}"]`);
  if (record.kind === "revision") return; // The history reader focuses the edit once it loads.
  const target = document.getElementById("comment-" + record.target);
  if (target && page?.contains(target)) {
    target.dataset.activityTarget = "";
    const focusTarget = target.querySelector("summary") ?? target;
    if (focusTarget === target) target.tabIndex = -1;
    focusTarget.focus({ preventScroll: true });
    target.scrollIntoView();
  } else {
    page?.scrollIntoView();
    announce("This activity record is unavailable.");
  }
}

function viewForHash(hash) {
  const record = activityTarget(hash);
  const page = ticketTarget(hash);
  if (page) return page.kind === "discussion" ? "ticket" : page.kind;
  if (record?.kind === "revision") return "history";
  if (record) return "ticket";
  if (["#about", "#about-idea", "#about-design", "#about-implementation", "#arena-workflow"].includes(hash)) return "about";
  if (hash.startsWith("#goal-") || ["#goals", "#workers", "#task-sources", "#demo-goal"].includes(hash)) return "priorities";
  if (["#activity", "#globe"].includes(hash)) return "work";
  return null;
}

function viewFromLocation() {
  const fragment = viewForHash(location.hash);
  if (fragment) return fragment;
  const query = new URLSearchParams(location.search);
  if (query.get("view") === "work") return "work";
  return location.hash || query.has("view") ? "priorities" : "splash";
}

function escape(value) {
  const entities = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  return String(value ?? "").replace(/[&<>"']/g, (character) => entities[character]);
}

function siteChevron(direction = "right") {
  return `<svg class="site-chevron" data-direction="${direction}" aria-hidden="true" focusable="false"><use href="#site-chevron-right"/></svg>`;
}

function githubProfile(login, { avatarOnly = false, chip = false } = {}) {
  const key = encodeURIComponent(login);
  const avatarLabel = avatarOnly ? ` class="arena-avatar" aria-label="${escape(login)}" title="${escape(login)}"` : ` class="arena-profile contributor-name${chip ? " site-tag" : ""}"`;
  return `<a${avatarLabel} href="https://github.com/${key}"><img src="https://avatars.githubusercontent.com/${key}?s=40" loading="lazy" alt="">${avatarOnly ? "" : escape(login)}</a>`;
}

function commentAuthor(direction) {
  if (direction.author_login) return githubProfile(direction.author_login, { chip: true });
  if (direction.arena_authored) {
    return '<span class="arena-profile site-tag" title="Illustrative Arena contributor"><svg width="16" height="16" fill="currentColor" aria-hidden="true"><use href="#site-mark-github"/></svg>arena-demo</span>';
  }
  return "Guest";
}

function githubIssueURL(id) {
  const repository = id.startsWith("website-") ? "Kernel-Science/physlib-website" : "leanprover-community/physlib";
  return `https://github.com/${repository}/issues/${id.split("-").at(-1)}`;
}

function isGithubIssue(id) {
  return /^(?:website-)?issue-\d+$/.test(id ?? "");
}

function taskByline(task, isSource = false) {
  const sourceId = isSource ? task.id : task.source_id;
  const githubIssue = isGithubIssue(sourceId);
  const voters = task.upvoters ?? [];
  const author = !isSource && !task.source_workspace && !githubIssue ? task.author_login : null;
  return `<div class="task-byline${githubIssue ? " issue-task-byline" : ""}">
    ${githubIssue || author ? `<div ${githubIssue ? `data-source-reporter="${escape(sourceId)}" hidden` : ""}><span>Submitter</span>${author ?
      githubProfile(author) :
      ""}</div>` : ""}
    ${voters.length || task.upvotes > 0 ? `<div><span>Upvotes</span>${voters.length ?
      `<div class="upvote-avatars">${voters.map((login) => githubProfile(login, { avatarOnly: voters.length > 1 })).join("")}</div>` :
      `<span>${task.upvotes}</span>`}</div>` : ""}
  </div>`;
}

function issueControls(sourceId) {
  if (!isGithubIssue(sourceId)) return "";
  const id = escape(sourceId);
  return `<div class="issue-actions" role="group" aria-label="GitHub issue">
    <p class="issue-context-note">Read the <button class="text-button issue-read-button" type="button"
      data-action="issue-view" data-issue="${id}" data-mode="issue" aria-controls="issue-panel-${id}" aria-expanded="false">full GitHub issue</button> before starting.</p>
    ${[["comment", "Comments"], ["edit", "Edits"]].map(([mode, label]) => `
      <button class="text-button" type="button" data-action="issue-view" data-issue="${id}"
        data-mode="${mode}" aria-controls="issue-panel-${id}" aria-expanded="false" hidden>${label}</button>
    `).join("")}
  </div>`;
}

function issueBody(sourceId, brief, excerpt = "") {
  return `<div class="prompt-body issue-body" id="issue-prompt-${escape(sourceId)}">
    <div data-issue-prompt>
      <div class="issue-prompt-heading">
        <h4>${brief || !excerpt ? "Agent prompt" : "GitHub issue excerpt"}</h4>
        <div class="prompt-actions" role="group" aria-label="Prompt actions">
          <button class="text-button" type="button" data-action="issue-editor" data-issue="${escape(sourceId)}" data-mode="edit">${brief ? "Edit prompt" : "Add agent prompt"}</button>
          <button class="text-button" type="button" data-action="prompt-discussion" data-issue="${escape(sourceId)}"
            aria-expanded="false" aria-controls="prompt-discussion-${escape(sourceId)}">Discuss prompt</button>
        </div>
      </div>
      <p data-issue-summary data-default-prompt="${escape(brief)}" data-issue-excerpt="${escape(excerpt)}">${escape(brief || excerpt)}</p>
      ${issueControls(sourceId)}
      <div data-prompt-revisions></div>
      <section class="issue-panel prompt-discussion" id="prompt-discussion-${escape(sourceId)}"
        data-prompt-discussion aria-label="Prompt discussion" hidden></section>
    </div>
    <div data-issue-edit-slot></div>
  </div>`;
}

function issuePanel(id) {
  return `<section class="issue-panel" aria-label="GitHub issue details" id="issue-panel-${escape(id)}" data-issue-panel="${escape(id)}" hidden></section>`;
}

function issueState(id) {
  if (!issuePanels.has(id)) issuePanels.set(id, {});
  return issuePanels.get(id);
}

function activeIssuePR(id) {
  const source = githubSources[id];
  if (source && "active_pr" in source) return source.active_pr;
  const payload = issuePanels.get(id)?.payload;
  const open = payload?.pull_requests?.filter((pr) => pr.will_close && pr.state === "OPEN");
  const pr = open?.find((item) => !item.isDraft) ?? open?.[0];
  return pr && { title: payload.issue.title, author: pr.author?.login, created_at: pr.createdAt, draft: pr.isDraft, url: pr.url };
}

function hasMergedClosingPR(id) {
  return issuePanels.get(id)?.payload?.pull_requests?.some((pr) => pr.will_close && pr.state === "MERGED");
}

function issueLifecycle(id) {
  const payload = issuePanels.get(id)?.payload;
  if ((payload && payload.issue.state !== "open") || hasMergedClosingPR(id)) return "resolved";
  const pr = activeIssuePR(id);
  if (pr) return pr.draft ? "draft" : "review";
  if (payload?.issue.assignees?.length) return "claimed";
  return "";
}

function issueHistory(history) {
  if (history?.state !== "available" || !history.edits?.length) return "";
  return `<details class="issue-history"><summary class="site-disclosure">${siteChevron()}Edited</summary>
    ${history.edits.map((edit) => `<details><summary class="site-disclosure">${siteChevron()}${escape(edit.editor_login || "GitHub contributor")} · ${escape(formatDate(edit.edited_at))}</summary>
      ${edit.diff ? `<pre>${escape(edit.diff)}</pre>` : "<p>GitHub did not return this revision’s changes.</p>"}`
      + "</details>").join("")}
    ${history.has_more ? "<p>See the issue on GitHub for earlier revisions.</p>" : ""}
  </details>`;
}

function issueMarkdown(markdown) {
  const inline = (value) => {
    const tokens = /(\x60([^\x60\n]+)\x60)|(\*\*([^*\n]+)\*\*)|\[([^\]\n]+)\]\((https:\/\/[^\s)]+)\)|(https:\/\/[^\s<>]+[^\s<>.,!?:;)\]])/g;
    let result = "";
    let offset = 0;
    for (const match of value.matchAll(tokens)) {
      const [, , code, , bold, label, link, bare] = match;
      result += escape(value.slice(offset, match.index));
      if (code) result += '<code>' + escape(code) + '</code>';
      else if (bold) result += '<strong>' + escape(bold) + '</strong>';
      else result += '<a href="' + escape(link ?? bare) + '">' + escape(label ?? bare) + '</a>';
      offset = match.index + match[0].length;
    }
    return result + escape(value.slice(offset));
  };
  markdown = markdown.replace(/\r\n/g, "\n");
  return markdown.split(/(\x60\x60\x60[^\n]*\n[\s\S]*?\x60\x60\x60)/).map((block) => {
    if (block.startsWith("\x60\x60\x60")) return `<pre>${escape(block.slice(block.indexOf("\n") + 1, -3).trimEnd())}</pre>`;
    return block.trim().split(/\n\s*\n/).filter(Boolean).map((part) => {
      if (/^---+$/.test(part)) return "";
      if (/^#{1,6} /.test(part)) return `<h4>${inline(part.replace(/^#+ /, ""))}</h4>`;
      if (part.startsWith("> ")) return '<blockquote>' + inline(part.replace(/^> /gm, "")) + '</blockquote>';
      const lines = part.split("\n");
      const bullets = /^\s*[-*+]\s+/;
      const numbered = /^\s*\d+\.\s+/;
      const marker = lines.every((line) => bullets.test(line)) ? bullets : lines.every((line) => numbered.test(line)) ? numbered : null;
      if (marker) {
        const tag = marker === bullets ? "ul" : "ol";
        return '<' + tag + '>' + lines.map((line) => '<li>' + inline(line.replace(marker, "")) + '</li>').join("") + '</' + tag + '>';
      }
      return '<p>' + inline(part) + '</p>';
    }).join("");
  }).join("");
}

function issueBodyMarkdown(text) {
  return issueMarkdown(text.replace(/^<!-- \/?physlib-arena-prompt -->[ \t]*\r?$/gm, ""));
}

function currentIssue(issue) {
  return `<div class="issue-comment-body issue-revision-body">
    <h4>${escape(issue.title)}</h4>
    ${issue.body ? issueBodyMarkdown(issue.body) : "<p>This issue has no description.</p>"}
  </div>`;
}

function issueRevisions(issue, id) {
  const history = issue.history;
  const edits = history.state === "available" ? history.edits : [];
  const latest = edits[0]?.diff === issue.body ? edits[0] : null;
  const group = `issue-revision-${escape(id)}`;
  const time = (edit) => `<time datetime="${escape(edit.edited_at)}">${escape(formatDate(edit.edited_at))}</time>`;
  return `<div class="issue-revision-list">
    <details class="issue-revision" name="${group}" open>
      <summary class="site-disclosure">${siteChevron()}<strong>Current GitHub issue</strong>${latest ? time(latest) : ""}</summary>
      ${currentIssue(issue)}
    </details>
    ${edits.slice(latest ? 1 : 0).map((edit) => `<details class="issue-revision" name="${group}">
      <summary class="site-disclosure">${siteChevron()}<span>${escape(edit.editor_login || "GitHub contributor")}</span>${time(edit)}</summary>
      <div class="issue-comment-body issue-revision-body">
        ${edit.diff ? (/^(?:diff --git |--- [^\n]+\n\+\+\+ |@@ )/m.test(edit.diff)
          ? "<pre>" + escape(edit.diff) + "</pre>" : issueBodyMarkdown(edit.diff)) : "<p>GitHub did not return text for this revision.</p>"}
      </div>
    </details>`).join("")}
    ${history.has_more || history.state !== "available" ?
      `<p class="issue-revision-link"><a href="${escape(sourceURL(issue.url))}">View history on GitHub ↗</a></p>` : ""}
  </div>`;
}

function issueSurface() {
  return view === "ticket" ? goalReading : taskSourceSection;
}

function paintIssue(id) {
  const panel = issueSurface().querySelector(`[data-issue-panel="${CSS.escape(id)}"]`);
  if (!panel) return;
  const state = issueState(id);
  const { payload, error } = state;
  const editingPrompt = state.mode === "edit";
  const issueView = editingPrompt ? null : state.view;
  const showPromptDiscussion = !editingPrompt && Boolean(state.promptDiscussion);
  const showComments = issueView === "comment" || showPromptDiscussion;
  const commentTarget = showPromptDiscussion ? "prompt" : "issue";
  const mode = state.mode ?? (showComments ? "comment" : null);
  const issue = payload?.issue;
  panel.hidden = !issueView;
  panel.parentElement.querySelector(".task-byline").hidden = editingPrompt;
  const editSlot = panel.parentElement.querySelector("[data-issue-edit-slot]");
  const summary = panel.parentElement.querySelector("[data-issue-summary]");
  const prompt = issue?.agent_prompt ?? summary.dataset.defaultPrompt;
  const promptView = summary.closest("[data-issue-prompt]");
  summary.textContent = prompt || summary.dataset.issueExcerpt;
  promptView.querySelector("h4").textContent = prompt || !summary.dataset.issueExcerpt ? "Agent prompt" : "GitHub issue excerpt";
  promptView.querySelector("button").textContent = prompt ? "Edit prompt" : "Add agent prompt";
  promptView.hidden = editingPrompt;
  summary.hidden = !summary.textContent;
  const promptDiscussion = promptView.querySelector("[data-prompt-discussion]");
  promptView.querySelector('[data-action="prompt-discussion"]').setAttribute("aria-expanded", String(showPromptDiscussion));
  promptDiscussion.hidden = !showPromptDiscussion;
  const revisions = issue?.prompt_revisions ?? [];
  const issueURL = githubIssueURL(id);
  const promptHistory = promptView.querySelector("[data-prompt-revisions]");
  const historyOpen = promptHistory.querySelector("details")?.open;
  promptHistory.innerHTML = revisions.length ? `<details class="prompt-revisions"${historyOpen ? " open" : ""}>
    <summary class="site-disclosure">${siteChevron()}Prompt history</summary>
    <ol>${revisions.map((revision) => `<li>
      <time datetime="${escape(revision.edited_at)}">${escape(formatDate(revision.edited_at))}</time>
      ${revision.editor_login ? `<span>${escape(revision.editor_login)}</span>` : ""}
      <div class="issue-comment-body">${revision.prompt === null ? "<p>Prompt removed.</p>" : issueMarkdown(revision.prompt)}</div>
    </li>`).join("")}</ol>
  </details>` : "";
  const active = document.activeElement;
  const selection = active.matches(".issue-editor textarea") && (
    panel.contains(active) || editSlot.contains(active) || promptDiscussion.contains(active))
    ? [active.selectionStart, active.selectionEnd] : null;
  const actions = panel.parentElement.querySelectorAll('[data-action="issue-editor"]');
  for (const action of actions) action.setAttribute("aria-expanded", String(action.dataset.mode === mode));
  for (const action of panel.parentElement.querySelectorAll('[data-action="issue-view"]')) {
    const view = action.dataset.mode;
    if (view !== "issue") {
      action.hidden = !issueView;
      const tally = view === "comment" ? (issue?.comment_count ?? githubSources[id]?.comments) : issue?.history?.count;
      const label = view === "comment" ? "Comments" : "Edits";
      action.textContent = Number.isInteger(tally) ? `${label} ${tally}` : label;
    }
    action.setAttribute("aria-expanded", String(view === issueView));
  }
  const comments = (payload?.comments ?? []).filter((comment) => !showPromptDiscussion || comment.prompt_text != null);
  const commentText = comments.map((comment) => `<li>
    <div class="comment-byline">${comment.author_login ? githubProfile(comment.author_login, { chip: true }) : "GitHub contributor"}
      ${!showPromptDiscussion && comment.prompt_text != null ? '<span>On prompt</span>' : ""}
      ${comment.created_at ? `<a class="comment-date" href="${escape(sourceURL(comment.url))}" title="Comment on GitHub"><time datetime="${escape(comment.created_at)}">${escape(formatDate(comment.created_at))}</time></a>` : ""}
      ${access.issue_write_session && comment.author_login?.toLowerCase() === access.user?.login?.toLowerCase() ?
        `<button class="text-button" type="button" data-action="issue-editor" data-mode="edit-comment" data-issue="${escape(id)}" data-comment="${comment.id}">Edit</button>
        <button class="text-button" type="button" data-action="issue-delete-comment" data-issue="${escape(id)}" data-comment="${comment.id}">Delete</button>` : ""}
      <button class="text-button comment-follow-up" type="button" data-action="draft-follow-up" data-issue="${escape(id)}" data-comment="${comment.id}">Draft issue</button>
    </div>
    <div class="issue-comment-body">${issueMarkdown(comment.prompt_text ?? comment.body)}</div>${issueHistory(comment.history)}</li>`).join("");
  const newComment = showPromptDiscussion ? state.promptDraft : state.commentDraft;
  const value = mode === "comment" ? newComment : state.body ??
    (editingPrompt ? prompt : state.baseline?.prompt_text ?? state.baseline?.body);
  const readyToPublish = access.issue_write_session && issue && !state.pending;
  const form = !mode ? "" : `<form class="issue-editor${mode === "comment" ? " issue-composer" : ""}" data-issue="${escape(id)}" data-mode="${mode}" data-target="${commentTarget}">
      <label>${editingPrompt ? "Agent prompt" : mode === "edit-comment" ? "Edit comment" :
        showPromptDiscussion ? "Comment on the prompt" : "Add a comment"}
        <textarea name="body" rows="3" required maxlength="65536">${escape(value)}</textarea>
      </label>
      <p class="issue-feedback" role="status" data-write-status></p>
      <div class="issue-editor-footer">
        ${!access.issue_writes ? '<span class="issue-feedback">Publishing is unavailable in this preview.</span>' : ""}
        <div class="prompt-tools">
          ${mode !== "comment" ? `<button type="button" class="text-button" data-action="issue-editor" data-issue="${escape(id)}">Cancel</button>` : ""}
          ${access.issue_writes && !access.issue_write_session
            ? '<button type="button" class="button" data-action="access">Sign in with GitHub</button>'
            : `<button type="submit" class="button primary"${readyToPublish ? "" : " disabled"}>${editingPrompt ? "Save prompt" : mode === "comment" ? "Post comment" : "Save comment"}</button>`}
        </div>
      </div>
    </form>`;
  editSlot.innerHTML = editingPrompt ? form : "";
  const githubFallback = `<p class="issue-feedback"><a href="${escape(issueURL)}">${showComments ? "View discussion on GitHub" : "View issue on GitHub"} ↗</a></p>`;
  const discussion = showComments ? `${error ? githubFallback : ""}
    ${issue && !commentText && !payload.next_page ?
      `<p>${showPromptDiscussion ? "No prompt comments yet." : "No comments yet."}</p>` : ""}
    ${commentText || payload?.next_page ? `<div class="issue-thread">
      ${commentText ? `<ul>${commentText}</ul>` : ""}
      ${payload.next_page ? `<button class="text-button" data-action="issue-more" data-issue="${escape(id)}" type="button">Load more comments</button>` : ""}
    </div>` : ""}
    ${form}` : "";
  panel.innerHTML = issueView === "issue" ?
    `<div class="issue-full">${issue ? currentIssue(issue) : githubFallback}</div>` :
    issueView === "edit" ?
      `${error ? githubFallback : ""}<div class="issue-revisions">${issue ? issueRevisions(issue, id) : ""}</div>` :
      showPromptDiscussion ? "" : discussion;
  promptDiscussion.innerHTML = showPromptDiscussion ? discussion : "";
  if (selection) {
    const textarea = (editingPrompt ? editSlot : showPromptDiscussion ? promptDiscussion : panel).querySelector(".issue-editor textarea");
    textarea?.focus({ preventScroll: true });
    textarea?.setSelectionRange(...selection);
  }
}

async function loadIssue(id, page = 1, force = false) {
  const state = issueState(id);
  if (state.pending && !force) return;
  const requestId = state.requestId = (state.requestId ?? 0) + 1;
  const previousLifecycle = issueLifecycle(id);
  state.pending = true;
  state.error = "";
  paintIssue(id);
  try {
    const payload = await request(`api/issue-detail?${new URLSearchParams({ id, page })}`);
    if (requestId !== state.requestId) return;
    if (page > 1) {
      const comments = new Map(state.payload.comments.map((item) => [item.id, item]));
      for (const item of payload.comments) comments.set(item.id, item);
      payload.comments = Array.from(comments.values());
    }
    state.payload = payload;
  } catch (error) {
    if (requestId === state.requestId) state.error = error.message;
  } finally {
    if (requestId === state.requestId) {
      state.pending = false;
      if (previousLifecycle !== issueLifecycle(id) && goals.some((goal) => goal.source_id === id && goal.queued)) renderGoals();
      else paintIssue(id);
    }
  }
}

function loadOpenIssue() {
  const panel = issueSurface().querySelector("[data-issue-panel]");
  if (!panel) return;
  const id = panel.dataset.issuePanel;
  const state = issueState(id);
  if (!state.payload && !state.pending && !state.error) loadIssue(id);
  else paintIssue(id);
}

function renderSourceAuthors() {
  for (const byline of issueSurface().querySelectorAll("[data-source-reporter]")) {
    const source = githubSources[byline.dataset.sourceReporter];
    if (!source?.reporter) continue;
    if (byline.dataset.author === source.reporter) continue;
    byline.dataset.author = source.reporter;
    byline.innerHTML = `<span>Submitter</span>${githubProfile(source.reporter)}`;
    byline.hidden = false;
  }
}

function rank(items) {
  return [...items].sort((first, second) => second.votes - first.votes);
}

function voteControls(item, kind) {
  const name = item.title;
  const vote = item.vote ?? (item.voted ? 1 : 0);
  const button = (value, verb, direction, prefix) => `<button type="button" class="vote-button" id="${prefix}-${escape(item.id)}"
    aria-label="${vote === value ? `Remove ${verb.toLowerCase()} from` : verb} ${escape(name)}" aria-pressed="${vote === value}"
    data-action="vote" data-kind="${kind}" data-id="${escape(item.id)}" data-vote-value="${value}" title="${verb}">
    ${siteChevron(direction)}</button>`;
  return `<div class="vote-controls" role="group" aria-label="Vote on ${escape(name)}">
    ${button(1, "Upvote", "up", "vote")}<span class="vote-score" aria-label="Score ${item.votes}">${item.votes}</span>${button(-1, "Downvote", "down", "downvote")}
  </div>`;
}

function seededRoadmap(goal) {
  if (!isPreviewGoal(goal.id)) return null;
  const { approach, alternative, tasks, review, source } = previewRoadmaps[goal.id];
  const draft = tasks.map(({ title, depends, output }, index) =>
    `${index + 1}. ${title}\n${output}${depends.length ? `\nDepends on ${depends.join(", ")}` : ""}`
  ).join("\n\n");
  if (goal.roadmap !== draft) return null;
  const href = `#roadmap/${encodeURIComponent(goal.id)}`;
  const url = sourceURL(source.url);
  return [
    { title: "", body: `<p>${escape(approach)}</p><p><strong>Alternative approach</strong> ${escape(alternative)}</p>` },
    ...tasks.map(({ title, depends, output }, index) => ({
      title: `${index + 1}. ${title}`, level: 1,
      body: `<p>${escape(output)}</p>${depends.length ? `<p class="roadmap-dependencies">Depends on ${depends.length === 1 ? "task" : "tasks"} ${depends.map((number) => `<a href="${href}/${number}">${number}</a>`).join(", ")}</p>` : ""}`
    })),
    { title: "Review criteria", level: 1, body: `<p>${escape(review)}</p>${url ? `<p><a href="${escape(url)}">${escape(source.title)} ↗</a></p>` : ""}` }
  ];
}

function authoredRoadmap(text) {
  const parts = [{ title: "", level: 0, blocks: [] }];
  let lines = [];
  let fence = null;
  const flush = () => {
    const content = escape(lines.join("\n"));
    if (fence) parts.at(-1).blocks.push(`<pre><code>${content}</code></pre>`);
    else if (lines.length) parts.at(-1).blocks.push(`<p>${content}</p>`);
    lines = [];
  };
  for (const line of text.replace(/\r\n?/g, "\n").split("\n")) {
    const marker = /^ {0,3}(`{3,}|~{3,})(.*)$/.exec(line);
    if (fence) {
      if (marker?.[1].startsWith(fence) && !marker[2].trim()) {
        flush();
        fence = null;
      } else lines.push(line);
      continue;
    }
    if (marker) {
      flush();
      fence = marker[1];
      continue;
    }
    const heading = /^(#{1,3})[ \t]+(\S.*?)\s*$/.exec(line);
    if (heading) {
      flush();
      parts.push({ title: heading[2], level: heading[1].length, blocks: [] });
    } else if (!line.trim()) flush();
    else lines.push(line);
  }
  flush();
  return parts.map(({ title, level, blocks }) => ({ title, level, body: blocks.join("") }));
}

function roadmapStepCount(roadmap) {
  let fence = "";
  let checklistCount = 0;
  let checked = 0;
  let numbered = 0;
  for (const line of (roadmap || "").split(/\r?\n/)) {
    const marker = /^ {0,3}(`{3,}|~{3,})(.*)$/.exec(line);
    if (marker) {
      if (!fence) fence = marker[1];
      else if (marker[1].startsWith(fence) && !marker[2].trim()) fence = "";
      continue;
    }
    if (fence) continue;
    const item = /^\s*(?:[-+*]|\d+[.)])\s+\[([ xX])\]\s+\S/.exec(line);
    if (item) {
      checklistCount++;
      if (item[1].toLowerCase() === "x") checked++;
    }
    if (/^\d+[.)]\s+\S/.test(line)) numbered++;
  }
  if (checklistCount) return `${checked}/${checklistCount} roadmap steps complete`;
  return numbered ? `${numbered} roadmap ${numbered === 1 ? "step" : "steps"}` : "";
}

function ticketProgress(goal) {
  const stage = goalPipelineStatus(goal);
  const canVolunteer = stage === "queued" && available(goal);
  const steps = roadmapStepCount(goal.roadmap);
  const stages = [...pipelineStatusLabels.keys()];
  const activeIndex = stages.indexOf(stage);
  return `<div class="ticket-progress" data-stage="${escape(stage)}" data-volunteer="${canVolunteer}">
    ${activeIndex < 0 ? "" : `<ol class="ticket-stages" aria-label="Ticket progress">${stages.map((key, index) =>
      `<li${index === activeIndex ? ' aria-current="step"' : index < activeIndex ? ' class="stage-passed"' : ""}>${escape(pipelineStatusLabels.get(key).short)}</li>`).join("")}</ol>`}
    ${steps || canVolunteer ? `<div class="ticket-work">${steps ? `<span>${escape(steps)}</span>` : ""}
      ${canVolunteer ? `<button type="button" class="button button--blue-dark" data-action="volunteer-agent" data-id="${escape(goal.id)}">Volunteer your agent</button>` : ""}</div>` : ""}
  </div>`;
}

function refreshTicketProgress() {
  const panel = goalReading.querySelector(".ticket-progress");
  const goal = panel && goals.find(({ id }) => id === openGoal);
  if (!goal) return;
  const stage = goalPipelineStatus(goal);
  if (stage !== panel.dataset.stage || String(stage === "queued" && available(goal)) !== panel.dataset.volunteer) {
    panel.outerHTML = ticketProgress(goal);
  }
}

function ticketNavigation(goal, active) {
  const key = encodeURIComponent(goal.id);
  const section = ticketTarget()?.section === "prompt" ? "prompt" : "steps";
  const link = (label, path, part) => {
    const selected = part ? active === "roadmap" && section === part : active === "ticket";
    return `<li><a class="site-nav-link site-sidebar-link" href="#${path}"${part ? ` data-roadmap-section="${part}"` : ""}${selected ? ' aria-current="location"' : ""}>${label}</a></li>`;
  };
  return `<aside class="page-editorial-sidebar ticket-sidebar"><nav aria-label="Ticket"><ul>
    ${link("Prompt", `roadmap/${key}/prompt`, "prompt")}
    ${link("Roadmap", `roadmap/${key}/steps`, "steps")}
    ${link("Discussion", `discussion/${key}`)}
  </ul></nav></aside>`;
}

function ticketActions(goal) {
  const history = goal && !isGithubIssue(goal.source_id)
    ? `<a class="ticket-history-link" href="#history/${encodeURIComponent(goal.id)}"${view === "history" ? ' aria-current="page"' : ""}>View history</a>` : "";
  return `<nav class="ticket-actions" aria-label="Ticket actions"><a class="button button--blue-dark site-back" href="#goals" data-back-to-goals>${siteChevron("left")}Back to Goals</a>${history}</nav>`;
}

function roadmapArticle(goal, edit, id, href) {
  const promptEdit = edit?.field === "description" ? edit : null;
  const roadmapEdit = edit?.field === "roadmap" ? edit : null;
  const parts = roadmapEdit || !goal.roadmap?.trim() ? [] : seededRoadmap(goal) ?? authoredRoadmap(goal.roadmap);
  const sections = parts.filter((part) => part.title);
  const singleTitle = sections.filter((section) => section.level === 1).length === 1;
  const contentsLevel = sections.reduce((level, section) => singleTitle && section.level === 1
    ? level : Math.min(level, section.level), Infinity);
  const contents = sections.map((section, index) => section.level === contentsLevel
    ? `<li><a href="${href}/${index + 1}">${escape(section.title)}</a></li>` : "").filter(Boolean);
  let number = 0;
  const rendered = parts.map(({ title, level, body: text }) => {
    if (!title) return text;
    const heading = level > contentsLevel ? "h4" : "h3";
    return `<section><${heading} id="roadmap-${id}-part-${++number}" tabindex="-1">${escape(title)}</${heading}>${text}</section>`;
  });
  let leadEnd = parts.length && !parts[0].title ? 1 : 0;
  if (singleTitle && sections[0].level === 1) leadEnd += 1;
  const lead = rendered.slice(0, leadEnd).join("");
  const body = rendered.slice(leadEnd).join("");
  return `<article class="goal-roadmap" id="roadmap-${id}" aria-labelledby="roadmap-title-${id}" data-ticket-id="${id}" tabindex="-1">
    <header class="draft-heading"><h1 id="roadmap-title-${id}">${escape(goal.title)}</h1></header>
    <section class="reader-roadmap" aria-labelledby="draft-roadmap-${id}">
    <header class="draft-heading"><h2 id="draft-roadmap-${id}">Roadmap</h2>
      ${edit ? "" : `<button type="button" class="text-button" data-action="edit-goal" data-id="${id}" data-edit-field="roadmap" ${editable(goal) ? "" : "hidden"}>Edit roadmap</button>`}
    </header>
    <section class="reader-prompt" aria-labelledby="prompt-${id}">
      ${ticketPrompt(goal, promptEdit, id, Boolean(roadmapEdit))}
    </section>
    <div id="steps-${id}" tabindex="-1">
    ${roadmapEdit ? `<form class="goal-edit-form" data-goal="${id}">
      <label>Draft roadmap <textarea id="roadmap-editor-${id}" name="roadmap" maxlength="1000000" rows="18" placeholder="List proposed tasks and any dependencies. Start section headings with #, ##, or ###.">${escape(roadmapEdit.roadmap)}</textarea></label>
      <p class="form-note" role="status">${escape(roadmapEdit.error)}</p>
      <div class="prompt-tools"><button class="button primary" type="submit">Save changes</button>
        <button class="text-button" type="button" data-action="cancel-goal-edit" data-id="${id}">Cancel</button></div>
      </form>` : `
      ${lead ? `<div class="roadmap-prose">${lead}</div>` : ""}
      ${contents.length ? `<nav class="roadmap-contents" aria-label="Roadmap contents"><h3>Contents</h3>
        <ul><li><a href="${href}/prompt">Prompt</a></li>${contents.join("")}</ul></nav>` : ""}
      ${body || !lead ? `<div class="roadmap-prose">${body || '<p class="draft-empty">No roadmap yet.</p>'}</div>` : ""}`}
    </div></section>
  </article>`;
}

function ticketPrompt(goal, edit, id, editingRoadmap) {
  const source = sourceURL(goal.source?.url);
  return `<div class="prompt-body">
    <div class="draft-heading"><h3 id="prompt-${id}" tabindex="-1">Prompt</h3>
      ${edit || editingRoadmap ? "" : `<button type="button" class="text-button" data-action="edit-goal" data-id="${id}" data-edit-field="description" ${editable(goal) ? "" : "hidden"}>Edit prompt</button>`}
    </div>
    ${edit ? `<form class="goal-edit-form" id="edit-ticket-${id}" data-goal="${id}">
    <label>Title <input name="title" maxlength="160" value="${escape(edit.title)}" required></label>
    <label>Prompt <textarea name="description" maxlength="2500" rows="3" required>${escape(edit.description)}</textarea></label>
    <label>What would count as an answer? <textarea name="evidence" maxlength="2500" rows="2" ${goal.queued ? "required" : ""}>${escape(edit.evidence)}</textarea></label>
    <p class="form-note" role="status">${escape(edit.error)}</p>
    <div class="prompt-tools"><button class="button primary" type="submit">Save changes</button>
      <button class="text-button" type="button" data-action="cancel-goal-edit" data-id="${id}">Cancel</button></div>
  </form>` : `
    ${goal.description ? `<p>${escape(goal.description)}</p>` : '<p class="draft-empty">No prompt yet.</p>'}
    ${goal.evidence ? `<p><strong>What would count as an answer?</strong> ${escape(goal.evidence)}</p>` : ""}
    ${source ? `<p><a href="${escape(source)}">${escape(goal.source.label || "Source")} ↗</a></p>` : ""}`}
  </div>`;
}

function goalDetails(goal, { inline = false } = {}) {
  const id = escape(goal.id);
  if (isGithubIssue(goal.source_id)) return `<div class="goal-details" id="details-${id}">
    ${taskByline(goal)}
    ${issueBody(goal.source_id, goal.description)}
    ${goal.queued ? `<div class="goal-brief-action"><button class="button button--blue-dark" type="button" data-action="copy-goal" data-id="${id}">Copy for your agent</button><a href="#workers">View claims and progress</a></div>` : ""}
    ${issuePanel(goal.source_id)}
  </div>`;
  const draft = directionDrafts.get(goal.id);
  const commentRevision = draft?.revision ?? goal.revision;
  const heading = inline ? "h4" : "h2";
  return `<div class="goal-details" id="details-${id}">
    <section class="directions" aria-labelledby="discussion-${id}">
      <header class="discussion-heading">
        <${heading} id="discussion-${id}" tabindex="-1">Discussion</${heading}>
        ${inline ? `<a href="#roadmap/${encodeURIComponent(goal.id)}">View Prompt and Roadmap <span aria-hidden="true">→</span></a>` : ""}
      </header>
      <ul class="direction-list">
        ${goal.directions.map((direction) => `<li class="direction-row">
          <div class="direction-comment" id="comment-${escape(direction.id)}">
          <div class="comment-byline">${commentAuthor(direction)}
            <span class="comment-time-reaction">
              ${direction.created_at ? `<time datetime="${escape(direction.created_at)}">${escape(formatDate(direction.created_at))}</time>` : ""}
              <button type="button" class="text-button comment-like" id="like-${escape(direction.id)}" data-action="vote" data-kind="direction" data-id="${escape(direction.id)}" data-vote-value="1" aria-pressed="${direction.liked}" aria-label="Like comment, ${direction.likes} ${direction.likes === 1 ? "like" : "likes"}" title="${direction.liked ? "Remove like" : "Like comment"}"><svg width="16" height="16" aria-hidden="true"><use href="#site-thumbsup"/></svg> ${direction.likes}</button>
            </span>
            ${direction.edited_at ? '<span>Edited</span>' : ""}</div>
          ${editingDirection?.id === direction.id ? `<form class="direction-form" data-goal="${id}" data-direction="${escape(direction.id)}">
            <textarea name="text" rows="3" maxlength="1000" required aria-label="Edit comment">${escape(editingDirection.text)}</textarea>
            <button class="button" type="submit">Save</button><button class="text-button" type="button" data-action="cancel-comment-edit" data-id="${escape(direction.id)}">Cancel</button></form>` : `
            <p class="direction-text">${escape(direction.text)}</p>
            ${direction.can_edit || direction.can_delete ? `<div class="comment-actions">
            ${direction.can_edit ? `<button class="text-button" type="button" data-action="edit-direction" data-id="${escape(direction.id)}" data-goal="${id}">Edit</button>` : ""}
            ${direction.can_delete ? `<button class="text-button direction-delete" type="button" data-action="delete-direction"
              data-id="${escape(direction.id)}" data-goal="${id}" aria-label="Delete comment">Delete</button>` : ""}</div>` : ""}`}
          </div>
        </li>`).join("")}
      </ul>
      <form class="direction-form direction-compose" data-goal="${id}" data-revision="${commentRevision}">
        <textarea name="text" rows="2" maxlength="1000" required aria-label="Add a comment" placeholder="Add a comment…">${escape(draft?.text)}</textarea>
        <button class="button button--blue-dark" type="submit">Comment</button>
      </form>
    </section>
  </div>`;
}

const historyFields = [
  ["title", "Title"], ["description", "Prompt"], ["evidence", "Answer criteria"],
  ["roadmap", "Roadmap"], ["category", "Category"], ["source", "Source"], ["queued", "Queue state"]
];

function revisionValue(revision, field) {
  if (field === "source") return [revision.source?.label, revision.source?.url].filter(Boolean).join("\n");
  if (field === "queued") return revision.queued ? "Queued" : "Draft";
  return revision[field] || "";
}

function changedFields(older, newer) {
  return historyFields.filter(([key]) => revisionValue(older, key) !== revisionValue(newer, key));
}

function revisionDiff(older, newer) {
  const fields = changedFields(older, newer);
  return fields.length ? `<dl class="revision-fields">${fields.map(([key, label]) => {
    const before = revisionValue(older, key);
    const after = revisionValue(newer, key);
    return `<dt>${label}</dt><dd>${before ? `<del>${escape(before)}</del>` : ""}${after ? `<ins>${escape(after)}</ins>` : ""}</dd>`;
  }).join("")}</dl>` : "<p>These versions have identical content.</p>";
}

function savedRevision(row) {
  return `<dl class="revision-fields">${historyFields.map(([key, label]) => {
    const value = revisionValue(row, key);
    return value ? `<dt>${label}</dt><dd>${escape(value)}</dd>` : "";
  }).join("")}</dl>`;
}

async function loadRevisionHistory(container, goalId) {
  try {
    const { revisions } = await request(`api/goals/revisions?${new URLSearchParams({ id: goalId })}`);
    if (!container.isConnected) return;
    if (!revisions.length) {
      container.textContent = "No saved edits yet.";
      return;
    }
    const key = encodeURIComponent(goalId);
    const historyURL = `#history/${key}`;
    const versionURL = (n) => `#question/${key}/revision/${n}`;
    const diffURL = (from, to) => `${historyURL}/diff/${from}/${to}`;
    const byVersion = new Map(revisions.map((r) => [r.revision, r]));
    const page = ticketTarget();
    const record = activityTarget();
    if (record?.kind === "revision" || page?.from) {
      const latest = byVersion.get(Number(record?.target ?? page?.to));
      const earlier = page?.from ? byVersion.get(page.from) : null;
      if (!latest || (page?.from && (!earlier || earlier.revision >= latest.revision))) {
        container.textContent = "This saved version or comparison is unavailable.";
        return;
      }
      const versionLink = (r) => `<a href="${versionURL(r.revision)}">Version ${r.revision}</a>`;
      container.innerHTML = earlier
        ? `<p class="history-caption">${versionLink(earlier)} → ${versionLink(latest)}</p>${revisionDiff(earlier, latest)}`
        : `<p class="history-caption">Version ${latest.revision}${latest.saved_at ? ` · ${escape(formatDate(latest.saved_at))}` : ""} ${latest.editor_login ? githubProfile(latest.editor_login, { chip: true }) : ""}</p>${savedRevision(latest)}`;
      return;
    }
    const multiple = revisions.length > 1;
    const rows = revisions.map((row, index) => {
      const previous = revisions[index + 1];
      const fields = previous ? changedFields(previous, row).map(([, label]) => label) : [];
      const summary = previous ? fields.join(", ") || "Ticket saved" : row.revision === 1 ? "Ticket opened" : "Earliest saved version";
      const n = row.revision;
      return `<tr>${multiple ? `<td><input type="radio" name="older" value="${n}" aria-label="Use version ${n} as earlier version" ${index === 1 ? "checked" : ""}></td>
        <td><input type="radio" name="newer" value="${n}" aria-label="Use version ${n} as later version" ${index === 0 ? "checked" : ""}></td>` : ""}
        <td><div class="history-entry"><a href="${versionURL(n)}" aria-label="Open version ${n}${row.saved_at ? ` from ${escape(formatDate(row.saved_at))}` : ""}">${row.saved_at ? `<time datetime="${escape(row.saved_at)}">${escape(formatDate(row.saved_at))}</time>` : `Version ${n}`}</a>
        ${index === 0 ? "<small>current</small>" : ""}${row.editor_login ? githubProfile(row.editor_login, { chip: true }) : ""}</div>
        <div class="history-entry">${escape(summary)}${previous ? `<a href="${diffURL(previous.revision, n)}">Compare with previous</a>` : ""}</div></td></tr>`;
    }).join("");
    container.innerHTML = `<form class="history-compare"><table class="ticket-history"><thead><tr>${multiple ? '<th scope="col">From</th><th scope="col">To</th>' : ""}
      <th scope="col">Saved edit</th></tr></thead><tbody>${rows}</tbody></table>
      ${multiple ? '<button class="button button--blue-dark" type="submit">Compare selected versions</button>' : ""}</form>`;
    if (!multiple) return;
    const form = container.querySelector("form");
    const constrainRange = () => {
      const from = Number(form.elements.older.value);
      const to = Number(form.elements.newer.value);
      for (const radio of form.querySelectorAll("input")) {
        radio.disabled = radio.name === "older" ? Number(radio.value) >= to : Number(radio.value) <= from;
      }
    };
    form.addEventListener("change", constrainRange);
    constrainRange();
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      location.hash = diffURL(form.elements.older.value, form.elements.newer.value);
    });
  } catch {
    container.innerHTML = 'History could not load. <button class="text-button" data-action="retry-goals">Try again</button>';
  }
}

function goalWorkers(goal) {
  return (workersByGoal.get(goal.id) ?? []).filter((worker) => worker.online || worker.revision === goal.revision);
}

function upstreamAssignment(goal) {
  return githubAssigned.find((issue) => issue.source_id === goal.source_id);
}

function goalPipelineStatus(goal) {
  const sourceId = goal.source_id ?? (isGithubIssue(goal.id) ? goal.id : null);
  if (issuePanels.get(sourceId)?.payload?.issue.state === "closed" && hasMergedClosingPR(sourceId)) return "done";
  const issueStatus = issueLifecycle(sourceId);
  if (issueStatus === "resolved") return "";
  const workers = goalWorkers(goal);
  if (issueStatus || goal.assignees?.length || githubSources[sourceId]?.assignees?.length ||
      upstreamAssignment({ source_id: sourceId }) || workers.length) return "in-progress";
  return goal.queued ? "queued" : "draft";
}

function available(goal) {
  return goal.queued && goalFeedState === "ready" && workerFeedState === "ready" &&
    (!isGithubIssue(goal.source_id) || githubAssignmentState === "ready") && !issueLifecycle(goal.source_id) &&
    goalWorkers(goal).length === 0 && !upstreamAssignment(goal);
}

function editable(goal) {
  return goal.can_manage_queue || (!goal.queued && goal.can_edit) || available(goal);
}

function queueGroups() {
  const groups = { waiting: [], claimed: [] };
  for (const goal of rank(goals)) {
    const issueStatus = issueLifecycle(goal.source_id);
    if (issueStatus === "resolved") continue;
    const workers = goalWorkers(goal);
    if (workers.length || (goal.queued && (upstreamAssignment(goal) || ["review", "draft", "claimed"].includes(issueStatus)))) groups.claimed.push(goal);
    else if (goal.queued) groups.waiting.push(goal);
  }
  return groups;
}

function renderQueue(groups = queueGroups()) {
  const ready = goalFeedState === "ready" && workerFeedState === "ready";
  const loading = goalFeedState === "loading" || workerFeedState === "loading";
  const upstreamReady = githubAssignmentState === "ready" || !goals.some((goal) => goal.queued && isGithubIssue(goal.source_id));
  const claimable = ready ? groups.waiting.filter(available) : [];
  const chosen = claimable.find((goal) => goal.id === openGoal) ?? claimable[0];
  const focused = document.activeElement;
  const queueScroll = queueStages.querySelector("#queue-order")?.scrollTop ?? 0;
  const previewSize = 4;
  const goalLink = (goal, body, current = false) => `<a class="queue-card-link" href="#goal-${escape(goal.id)}"
    data-queue-focus="${escape(goal.id)}"${current ? ' aria-current="true"' : ""}>${body}</a>`;
  const prClaim = (pr, link) => ({
    people: pr.author ? githubProfile(pr.author) : "GitHub contributor",
    link,
    time: pr.created_at,
    timeLabel: "PR opened",
    status: pr.draft ? "Draft PR" : "In review",
    evidence: sourceURL(pr.url),
    evidenceLabel: "View PR",
  });
  const claimFromGoal = (goal) => {
    const pr = activeIssuePR(goal.source_id);
    const link = goalLink(goal, escape(goal.title));
    if (pr) return prClaim(pr, link);
    const workers = goalWorkers(goal);
    const worker = workers.find((entry) => entry.online) ?? workers[0];
    const upstream = upstreamAssignment(goal);
    const assignees = upstream?.assignees ?? issuePanels.get(goal.source_id)?.payload?.issue.assignees;
    return {
      people: worker ? (worker.owner_github ? githubProfile(worker.owner_github) : escape(worker.name)) :
        (assignees ?? []).map((login) => githubProfile(login)).join(""),
      link,
      time: worker?.claimed_at ?? upstream?.claimed_at,
      status: worker ? workerStatus[worker.status] ?? worker.status : "Assigned on GitHub",
      summary: worker?.summary,
      evidence: sourceURL(worker?.evidence_url),
      evidenceLabel: "View work",
    };
  };
  const claims = groups.claimed.map(claimFromGoal);
  claims.sort((a, b) => (Date.parse(b.time) || 0) - (Date.parse(a.time) || 0));
  const queueMessage = goalFeedState === "error" ? "Couldn’t load queued tickets." :
    workerFeedState === "error" ? "Couldn’t refresh agent claims." : "Checking the queue…";
  const upstreamMessage = githubAssignmentState === "loading" ? "Checking GitHub assignments…" :
    githubAssignmentState === "stale" ? "Showing the last available GitHub assignments." : "GitHub assignments are unavailable.";
  const claimMessage = ready ? (upstreamReady ? "" : upstreamMessage) :
    claims.length ? "Showing the last available claims." : "Current claims are unavailable.";
  queueCount.textContent = ready ? String(groups.waiting.length) : "";
  const claimed = `<section class="queue-stage" id="workers" aria-labelledby="queue-claims-title">
    <div class="panel-heading queue-stage-heading"><h3 id="queue-claims-title">Claimed</h3><span class="queue-count">${ready && upstreamReady ? claims.length : ""}</span></div>
    ${claimMessage && !loading ? `<p role="status">${claimMessage}</p>` : ""}
    ${claims.length ? `<ul>${claims.map(({ people, link, time, timeLabel = "Claimed", status, evidence, evidenceLabel, summary }) => `<li>
      <div class="queue-claim-line"><div class="queue-people">${people}</div>
        <div class="queue-claim-task">${link}
          ${evidence ? `<a class="queue-evidence" href="${escape(evidence)}" rel="noreferrer">${escape(evidenceLabel)} ↗</a>` : ""}
          ${status ? `<small>${escape(status)}</small>` : ""}</div>
        ${time ? `<time datetime="${escape(time)}" title="${escape(`${timeLabel} ${formatDate(time)}`)}"></time>` : ""}</div>
      ${summary ? `<p class="queue-progress">${escape(summary)}</p>` : ""}
    </li>`).join("")}</ul>` : ready && upstreamReady ? "<p>No current claims.</p>" : ""}
  </section>`;
  const markup = `<section class="queue-stage" id="queue-next" aria-label="Waiting for an agent">
    ${!ready ? `<p role="status">${queueMessage}</p>` :
      groups.waiting.length ? `<ol id="queue-order"${groups.waiting.length > previewSize ? ' tabindex="0"' : ""} aria-label="Tickets in priority order">${groups.waiting.map((goal, index) => `<li>${goalLink(goal,
        `<span class="queue-position" aria-hidden="true">${index + 1}</span><span class="queue-ticket"><span class="queue-title">${escape(goal.title)}</span></span>`,
        goal.id === chosen?.id)}</li>`).join("")}</ol>` : "<p>No tickets waiting.</p>"}
    </section>
    ${claimed}
    <section class="issue-picker queue-copy" aria-label="Add your agent">
      <h3>Add your agent</h3>
      <div class="issue-copy"><p>${chosen ? "Paste the prompt to get started. " : ""}<a class="agent-guide-link" href="agent-guide.txt">Agent guide ↗</a></p>
      <button type="button" class="button button--blue-dark" data-action="copy-goal" data-queue-focus="copy"
        ${chosen ? `data-id="${escape(chosen.id)}" aria-label="Copy ${escape(chosen.title)} for your agent"` : "disabled"}>Copy for your agent</button></div>
    </section>`;
  queueStages.setAttribute("aria-busy", String(loading));
  if (markup !== lastQueueMarkup) {
    const marker = queueStages.contains(focused) ? focused.dataset.queueFocus : null;
    queueStages.innerHTML = markup;
    lastQueueMarkup = markup;
    const order = queueStages.querySelector("#queue-order");
    if (order) order.scrollTop = queueScroll;
    if (marker) queueStages.querySelector(`[data-queue-focus="${CSS.escape(marker)}"]`)?.focus({ preventScroll: true });
  }
  const now = Date.now();
  for (const time of queueStages.querySelectorAll("time")) {
    const days = Math.floor((now - Date.parse(time.dateTime)) / 86400000);
    const age = days >= 365 ? `${Math.floor(days / 365)}y` :
      days >= 30 ? `${Math.floor(days / 30)}mo` : workerAge(time.dateTime, now).replace(/ ago$/, "");
    if (time.textContent !== age) time.textContent = age;
  }
  for (const edit of goalReading.querySelectorAll('[data-action="edit-goal"]')) {
    const goal = goals.find((item) => item.id === edit.dataset.id);
    if (goal) edit.hidden = !editable(goal);
  }
  renderSourceAuthors();
}

function refreshGoalPipeline() {
  if (!goalPipelineDirty || goalFeedState !== "ready" || view !== "priorities" || mutating ||
      inlineEdit || editingDirection || directionDrafts.has(openGoal) || goalList.contains(document.activeElement)) return false;
  renderGoals();
  return true;
}

function readingView(mode = view) {
  return ["ticket", "roadmap", "history"].includes(mode);
}

function renderGoalReading() {
  const goal = goals.find(({ id }) => id === openGoal);
  goalReading.setAttribute("aria-label", view === "roadmap" ? "Roadmap" : view === "history" ? "Ticket history" : "Ticket discussion");
  goalReading.setAttribute("aria-busy", String(goalFeedState === "loading"));
  if (!goal) {
    const notice = goalFeedState === "error"
      ? 'This ticket could not load. <button type="button" class="text-button" data-action="retry-goals">Try again</button>'
      : goalFeedState === "loading" ? "Loading ticket…" : "This ticket is unavailable.";
    goalReading.innerHTML = `${ticketActions(null)}<p>${notice}</p>`;
    return;
  }
  const id = escape(goal.id);
  const issue = isGithubIssue(goal.source_id);
  const roadmap = view === "roadmap" && !issue;
  const roadmapLink = `#roadmap/${encodeURIComponent(goal.id)}`;
  document.title = `${goal.title} · ${roadmap ? "Roadmap" : view === "history" ? "History" : "Discussion"} · Physlib Arena`;
  const edit = inlineEdit?.id === goal.id ? inlineEdit : null;
  const article = roadmap ? roadmapArticle(goal, edit, id, roadmapLink) : `
    <article class="ticket-page" id="goal-${id}" data-ticket-id="${id}" aria-labelledby="ticket-title-${id}">
      <header class="${issue ? "ticket-page-header" : "draft-heading"}">
        <h1 id="ticket-title-${id}" tabindex="-1">${escape(goal.title)}</h1>
        ${issue ? `${questionMeta(goal)}${voteControls(goal, "goal")}` : ""}
      </header>
      ${view === "history" && !issue ? '<section><h2>Edit history</h2><div data-history-reader>Loading history…</div></section>' : goalDetails(goal)}
    </article>`;
  goalReading.innerHTML = `${ticketActions(goal)}<div class="ticket-layout">${issue ? "" : ticketNavigation(goal, view)}
    ${article}<aside class="ticket-status" aria-label="Ticket status">${ticketProgress(goal)}</aside></div>`;
  if (view === "history" && !issue) loadRevisionHistory(goalReading.querySelector("[data-history-reader]"), goal.id);
  if (issue) loadOpenIssue();
}

function updateGoalWorkers(workers, { error = false, githubAssigned: assignments, githubSources: sources, githubAssignmentState: upstreamState } = {}) {
  globeUI.updateWorkers(workers);
  workerFeedState = error ? "error" : "ready";
  if (!error) {
    const previous = goals.map(goalPipelineStatus);
    if (Array.isArray(assignments)) githubAssigned = assignments;
    if (sources) githubSources = sources;
    githubAssignmentState = upstreamState ?? "unavailable";
    workersByGoal = new Map();
    for (const worker of workers.filter((entry) => entry.online || (entry.revision != null && entry.status === "evidence-ready"))) {
      const rows = workersByGoal.get(worker.goal_id) ?? [];
      rows.push(worker);
      workersByGoal.set(worker.goal_id, rows);
    }
    goalPipelineDirty ||= goals.some((goal, index) => goalPipelineStatus(goal) !== previous[index]);
  }
  refreshTicketProgress();
  if (!refreshGoalPipeline()) renderQueue();
}

function renderGoals() {
  goalPipelineDirty = false;
  if (readingView()) {
    goalList.replaceChildren();
    renderGoalReading();
    renderQueue();
    return;
  }
  goalReading.replaceChildren();
  const query = taskSourceFilter.elements.namedItem("q").value.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const native = goals.filter((goal) => !goal.source_id);
  const published = native.filter((goal) => {
    const text = [goal.title, goal.category, goal.description, goal.evidence, ...goal.directions.map((entry) => entry.text)].join(" ").toLowerCase();
    return matchesGoalFilters(goal) && query.every((term) => text.includes(term));
  });
  published.sort(compareTickets);
  const matchingCount = published.length;
  const selected = goals.find((goal) => goal.id === openGoal);
  if (selected && !published.includes(selected)) published.unshift(selected);
  visibleSourceIds = new Set();
  goalList.setAttribute("aria-busy", "false");
  taskSourceStatus.textContent = `${matchingCount} ${matchingCount === 1 ? "ticket" : "tickets"}${matchingCount !== native.length ? ` of ${native.length}` : ""}`;
  function card(goal) {
    const id = escape(goal.id);
    const expanded = goal.id === openGoal;
    return `<article class="goal${expanded ? " goal-open" : ""}" id="goal-${id}" data-ticket-id="${id}">
      <div class="goal-row" data-open-goal="${id}">
        <div class="goal-vote">${voteControls(goal, "goal")}</div>
        <div class="goal-copy">
          <h3><button class="goal-title" id="title-${id}" type="button" data-action="toggle-inline-goal" data-id="${id}"
            aria-expanded="${expanded}" aria-controls="details-${id}">${escape(goal.title)}</button></h3>
          ${goal.description ? `<p class="goal-summary">${escape(goal.description)}</p>` : ""}
          ${questionMeta(goal)}
        </div>
      </div>
      ${expanded ? goalDetails(goal, { inline: true }) : `<div id="details-${id}" hidden></div>`}
    </article>`;
  }
  goalList.innerHTML = published.length ? `<div class="prompt-list">${published.map(card).join("")}</div>` : `<p class="goal-list-empty">${native.length ? "No tickets match these filters." : "No tickets yet."}</p>`;
  taskSourceResults.replaceChildren();
  updateGoalListView();
  renderQueue();
  if (isGithubIssue(selected?.source_id)) loadOpenIssue();
  globeUI.refreshPeople();
}

function formatDate(value) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "" : dateFormat.format(date);
}

function editInPlace(goal, suggestion = "", error = "", field = "description") {
  const saved = inlineEdit?.id === goal.id && inlineEdit.field === field ? inlineEdit : { ...goal };
  const description = [saved.description, suggestion].filter(Boolean).join("\n\n");
  inlineEdit = { ...saved, field, description: description.length <= 2500 ? description : saved.description,
    error: description.length > 2500 ? "Shorten the goal before adding this suggestion." : error };
  openGoal = goal.id;
  openSource = null;
  renderGoals();
  const editor = field === "roadmap" ? document.getElementById(`roadmap-editor-${goal.id}`) :
    document.getElementById(`edit-ticket-${goal.id}`)?.elements.description;
  editor?.focus({ preventScroll: field !== "roadmap" });
}

function focusTicketEdit(id, field) {
  goalReading.querySelector(`[data-edit-field="${field}"][data-id="${CSS.escape(id)}"]`)?.focus();
}

function setView(mode) {
  const previous = view;
  view = mode;
  const splash = view === "splash";
  const about = view === "about";
  const working = view === "work";
  const reading = readingView();
  document.body.dataset.view = view;
  if (!reading) document.title = "Physlib Arena";
  document.querySelector("#arena-splash").hidden = !splash;
  arenaWorkspace.hidden = splash || about;
  document.querySelector("#about").hidden = !about;
  for (const link of document.querySelectorAll("[data-arena-view]")) {
    if (link.dataset.arenaView === (reading ? "priorities" : view)) link.setAttribute("aria-current", "location");
    else link.removeAttribute("aria-current");
  }
  if (splash) {
    if (previous) document.getElementById("arena-splash-title").focus({ preventScroll: true });
    return;
  }
  if (about) {
    if (previous && location.hash === "#about") document.getElementById("arena-about-title").focus({ preventScroll: true });
    return;
  }
  document.querySelector("#goals").hidden = reading;
  document.querySelector("#goal-workspace").hidden = working || reading;
  goalReading.hidden = !reading;
  goalFilters.hidden = working || reading;
  document.querySelector("#activity").hidden = !working;
  document.querySelector("#add-goal").hidden = working || reading;
  document.querySelector("#arena-workspace-title").textContent = working ? "Activity" : "Goals";
  if (!workerUI) {
    workerUI = initWorkers({ request, formatDate, announce, onUpdate: updateGoalWorkers });
    loadGoals();
  }
  if (working) {
    loadQuestionActivity();
    globeUI.show();
    issuesModule ||= import("./issue-picker.js?v=8").then(({ initIssuePicker }) => initIssuePicker({ request, announce }));
    issuesModule.then((showIssues) => showIssues()).catch(() => {});
  }
  if ((previous === "splash" || previous === "about") && view === "priorities") {
    goalFilters.focus({ preventScroll: true });
  }
}

function setAccess(next) {
  access = next;
  accessButton.hidden = Boolean(access.user);
  account.hidden = !access.user;
  if (account.hidden) account.open = false;
  document.querySelector("#account-login").innerHTML = access.user ? githubProfile(access.user.login) : "";
}

document.addEventListener("click", (event) => {
  if (account.open && !account.contains(event.target)) account.open = false;
});
account.addEventListener("keydown", (event) => {
  if (account.open && event.key === "Escape") {
    account.open = false;
    account.querySelector("summary").focus();
  }
});

function askForAccess() {
  const configured = access.required && Boolean(access.sign_in);
  const explanation = document.querySelector("#access-description");
  explanation.textContent = configured ? "Use your GitHub account to vote, comment, edit a prompt, or connect an agent." :
    "GitHub sign-in is unavailable in this preview.";
  accessLink.hidden = !configured;
  if (configured) {
    const url = new URL(access.sign_in, location.href);
    const goalId = document.activeElement?.closest("[data-ticket-id]")?.dataset.ticketId ?? (readingView() ? openGoal : null);
    url.searchParams.set("return", goalId ? `#goal-${goalId}` : (view === "about" ? "#goals" : (location.hash || "#goals")));
    accessLink.href = url;
  } else accessLink.removeAttribute("href");
  if (!accessDialog.open) accessDialog.showModal();
}

function canWrite() {
  if (access.allowed) return true;
  askForAccess();
  return false;
}

async function request(path, payload) {
  const options = payload ? {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  } : {};
  const response = await fetch(path, options);
  const result = await response.json();
  if (!response.ok) {
    if (response.status === 401 && result.error === "Sign in with GitHub to make changes.") {
      setAccess({ ...access, required: true, allowed: false, user: null });
      if (document.querySelector("dialog[open]")) document.querySelector("dialog[open]").close();
      askForAccess();
    }
    throw new Error(result.error || "Request failed.");
  }
  return result;
}

function announce(message) {
  clearTimeout(toastTimeout);
  status.textContent = message;
  toastTimeout = setTimeout(() => { status.textContent = ""; }, 3800);
}

async function loadGoals() {
  const needsInlineFocus = goalFeedState !== "ready" || !goals.some((goal) => goal.id === openGoal);
  if (goalFeedState === "error") {
    goalFeedState = "loading";
    renderQueue();
  }
  try {
    const board = await request("api/board");
    goals = board.goals;
    goalFeedState = "ready";
    if (location.hash === "#demo-goal") {
      openFormerDemo();
      setView(viewFromLocation());
    }
    const focusedListId = goalList.contains(document.activeElement) ? document.activeElement.id : null;
    renderGoals();
    if (focusedListId) document.getElementById(focusedListId)?.focus({ preventScroll: true });
    const page = ticketTarget();
    if (activityTarget()) scrollToActivityRecord();
    else if (page?.kind === "roadmap") scrollToRoadmap(page);
    else if (view === "ticket" || (view === "priorities" && openGoal && needsInlineFocus && !focusedListId)) focusTicket(openGoal);
  } catch {
    goalFeedState = "error";
    if (readingView()) renderGoalReading();
    else {
      goalList.setAttribute("aria-busy", "false");
      goalList.innerHTML = '<p class="loading">Goals could not load. <button type="button" class="text-button" data-action="retry-goals">Try again</button></p>';
    }
    renderQueue();
  }
}

document.addEventListener("click", async (event) => {
  const row = event.target.closest("[data-open-goal], [data-open-source]");
  if (row && !event.target.closest("button, a, input, select, textarea, label")) {
    row.querySelector(".goal-title")?.click();
    return;
  }
  const anchor = event.target.closest('a[href^="#goal-"], a[data-back-to-goals]');
  if (anchor && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey) {
    event.preventDefault();
    if (proposal.open) proposal.close();
    const destination = new URL(location.href);
    destination.hash = anchor.hash;
    destination.searchParams.delete("view");
    if (destination.href !== location.href) history.pushState(null, "", destination);
    applyLocation();
    return;
  }
  const button = event.target.closest("button");
  if (!button) return;
  const { action, id, kind } = button.dataset;
  if (action === "toggle-inline-goal") {
    const url = new URL(location.href);
    url.hash = openGoal === id ? "#goals" : `#goal-${id}`;
    url.searchParams.delete("view");
    history.pushState(null, "", url);
    applyLocation();
    return;
  }
  if (action === "retry-question-activity") return loadQuestionActivity();
  if (action === "retry-goals") return loadGoals();
  if (action === "retry-sources") return loadTaskSources(taskSourceOffset, taskSourceBack);
  if (action === "issue-editor") {
    const source = button.dataset.issue;
    const state = issueState(source);
    const closingPrompt = state.mode === "edit" && !button.dataset.mode;
    const card = button.closest(".goal-details");
    state.mode = state.mode === button.dataset.mode ? null : button.dataset.mode;
    state.body = undefined;
    state.baseline = state.mode === "edit" ? state.payload?.issue :
      state.mode === "edit-comment" ? state.payload?.comments.find((comment) => comment.id === Number(button.dataset.comment)) : null;
    if (state.mode && access.issue_writes && !state.payload && !state.pending) loadIssue(source);
    else paintIssue(source);
    if (state.mode) {
      card?.querySelector(".issue-editor textarea")?.focus();
    } else if (closingPrompt) {
      card?.querySelector('[data-action="issue-editor"][data-mode="edit"]')?.focus();
    }
    return;
  }
  if (action === "draft-follow-up") {
    const sourceId = button.dataset.issue;
    const comment = issuePanels.get(sourceId)?.payload?.comments.find((entry) => entry.id === Number(button.dataset.comment));
    if (comment?.url) openDraft(sourceId, comment);
    return;
  }
  if (action === "issue-delete-comment") {
    if (!window.confirm("Delete your comment from GitHub?")) return;
    button.disabled = true;
    try {
      await request("api/issue-write", { action: "delete-comment", source_id: button.dataset.issue, comment_id: Number(button.dataset.comment) });
      await loadIssue(button.dataset.issue, 1, true);
      announce("Comment deleted from GitHub.");
    } catch (error) {
      announce(error.message);
    } finally {
      button.disabled = false;
    }
    return;
  }
  if (action === "prompt-discussion") {
    const source = button.dataset.issue;
    const state = issueState(source);
    state.promptDiscussion = !state.promptDiscussion;
    state.view = null;
    state.mode = null;
    if (state.promptDiscussion && !state.payload && !state.pending) loadIssue(source);
    else paintIssue(source);
    return;
  }
  if (action === "issue-view") {
    const source = button.dataset.issue;
    const state = issueState(source);
    const chosen = button.dataset.mode;
    state.view = state.view === chosen ? (chosen === "issue" ? null : "issue") : chosen;
    state.promptDiscussion = false;
    state.mode = null;
    if (state.view && !state.payload && !state.pending) loadIssue(source);
    else paintIssue(source);
    return;
  }
  if (action === "issue-more") {
    const state = issueState(button.dataset.issue);
    if (state.payload?.next_page) loadIssue(button.dataset.issue, state.payload.next_page);
    return;
  }
  if (action === "sources-next" && taskSourceNext != null) return loadTaskSources(taskSourceNext, [...taskSourceBack, taskSourceOffset]);
  if (action === "sources-previous" && taskSourceBack.length) return loadTaskSources(taskSourceBack.at(-1), taskSourceBack.slice(0, -1));
  if (action === "expand-source") {
    openSource = openSource === id ? null : id;
    openGoal = null;
    renderGoals();
    document.getElementById(`source-title-${id}`)?.focus({ preventScroll: true });
    return;
  }
  if (action === "edit-source") {
    if (mutating || !canWrite()) return;
    const commentDraft = button.closest(".directions").querySelector("textarea").value;
    mutating = button.disabled = true;
    try {
      const board = await request("api/source-goal", { id });
      goals = board.goals;
      const goal = goals.find((item) => item.id === board.created);
      if (goal && editable(goal)) {
        if (commentDraft) directionDrafts.set(goal.id, { text: commentDraft, revision: goal.revision });
        editInPlace(goal);
      }
      else announce("This goal’s prompt is already owned by another contributor.");
    } catch (error) {
      announce(error.message);
    } finally {
      mutating = button.disabled = false;
    }
    return;
  }
  if (action === "access") {
    await accessReady;
    if (!access.user) askForAccess();
    return;
  }
  if (action === "close-access") return accessDialog.close();
  if (action === "github-logout") {
    try {
      await request(access.sign_out ?? "auth/github/logout", {});
      setAccess(await request("api/access"));
      if (workerUI) await loadGoals();
      accessButton.focus();
    } catch (error) {
      announce(error.message);
    }
    return;
  }
  if (action === "propose") return canWrite() && openDraft();
  if (action === "close-proposal") return proposal.close();
  if (action === "delete-direction") {
    if (mutating || !canWrite() || !window.confirm("Delete this comment?")) return;
    mutating = button.disabled = true;
    try {
      const board = await request("api/directions/delete", { id });
      goals = board.goals;
      renderGoals();
      arenaWorkspace.querySelector(`.direction-compose[data-goal="${CSS.escape(button.dataset.goal)}"] textarea`)?.focus();
      announce("Comment deleted.");
    } catch (error) {
      announce(error.message);
    } finally {
      mutating = button.disabled = false;
    }
    return;
  }
  if (action === "edit-goal") {
    const goal = goals.find((item) => item.id === id);
    if (goal && editable(goal) && canWrite()) editInPlace(goal, "", "", button.dataset.editField);
    return;
  }
  if (action === "cancel-goal-edit") {
    const field = inlineEdit?.field;
    inlineEdit = null;
    renderGoals();
    focusTicketEdit(id, field);
    return;
  }
  if (action === "edit-direction") {
    const direction = goals.find((goal) => goal.id === button.dataset.goal)?.directions.find((item) => item.id === id);
    if (direction?.can_edit && canWrite()) {
      editingDirection = { id, text: direction.text };
      renderGoals();
      document.getElementById(`comment-${id}`)?.querySelector("textarea").focus();
    }
    return;
  }
  if (action === "cancel-comment-edit") {
    editingDirection = null;
    renderGoals();
    document.getElementById(`comment-${id}`)?.querySelector('[data-action="edit-direction"]').focus();
    return;
  }
  if (action === "toggle-goal-queue") {
    const goal = goals.find((item) => item.id === id);
    if (mutating || !(goal?.can_manage_queue ?? goal?.can_edit) || !canWrite()) return;
    const queued = !goal.queued;
    if (queued && (!goal.description || !goal.evidence)) {
      editInPlace(goal, "", "Add the task and checks before queueing.");
      return;
    }
    mutating = button.disabled = true;
    try {
      const board = await request("api/goals/queue", { id, queued, revision: goal.revision ?? 1 });
      goals = board.goals;
      renderGoals();
      document.getElementById(button.id)?.focus({ preventScroll: true });
      announce(queued ? "Task queued for agents." : "Task paused.");
    } catch (error) {
      announce(error.message);
    } finally {
      mutating = button.disabled = false;
    }
    return;
  }
  if (action === "volunteer-agent") {
    const goal = goals.find((item) => item.id === id);
    if (goal && goalPipelineStatus(goal) === "queued" && available(goal) && canWrite()) return workerUI.connect(goal);
    return;
  }
  if (action === "copy-goal") {
    const goal = goals.find((item) => item.id === id);
    if (!goal?.queued || (button.dataset.queueFocus === "copy" && !available(goal))) return;
    if (available(goal) && access.allowed) return workerUI.connect(goal);
    const taskBrief = fetch(`briefs/${encodeURIComponent(goal.id)}.txt`)
      .then((response) => response.ok ? response.text() : goal.brief).catch(() => goal.brief);
    const prepared = taskBrief.then((task) => ({ text: [
      `Read ${agentGuideURL} to get started with Physlib Arena.`,
      "Ask me for a current Arena claim ticket before starting work.",
      task
    ].filter(Boolean).join("\n\n") }));
    const clipboardWrite = writePreparedBrief(prepared);
    const { text } = await prepared;
    try {
      if (!clipboardWrite || !await clipboardWrite) await navigator.clipboard.writeText(text);
      announce("Agent instructions copied.");
    } catch {
      workerUI.showCopyDialog(text, "Copy the selected ticket brief and paste it into your agent.");
    }
    return;
  }
  if (action !== "vote" || mutating || !canWrite()) return;
  mutating = true;
  button.disabled = true;
  try {
    const direction = Number(button.dataset.voteValue);
    const value = button.getAttribute("aria-pressed") === "true" ? 0 : direction;
    if (kind === "source") {
      const result = await request("api/source-vote", { id, value });
      taskSources = taskSources.map((task) => task.id === id ? { ...task, ...result } : task);
      renderTaskSources();
    } else {
      const board = await request("api/vote", { kind, id, value });
      goals = board.goals;
      renderGoals();
    }
    document.getElementById(button.id)?.focus({ preventScroll: true });
    announce(kind === "direction" ? (value ? "Comment liked." : "Like removed.") : `${direction === 1 ? "Upvote" : "Downvote"} ${value ? "recorded" : "removed"}.`);
  } catch (error) {
    announce(error.message);
  } finally {
    mutating = false;
    button.disabled = false;
  }
});

arenaWorkspace.addEventListener("input", (event) => {
  if (event.target.form?.matches(".goal-edit-form") && inlineEdit) {
    inlineEdit[event.target.name] = event.target.value;
    return;
  }
  const form = event.target.closest(".direction-form");
  if (!form) return;
  if (form.dataset.direction) {
    if (editingDirection?.id === form.dataset.direction) editingDirection.text = event.target.value;
    return;
  }
  const text = form.elements.text.value;
  if (text) directionDrafts.set(form.dataset.goal, { text, revision: Number(form.dataset.revision) });
  else {
    directionDrafts.delete(form.dataset.goal);
    const current = goals.find((goal) => goal.id === form.dataset.goal);
    if (current) form.dataset.revision = String(current.revision);
  }
});

goalList.addEventListener("focusout", () => setTimeout(refreshGoalPipeline, 0));

function closeFilteredTicket() {
  if (view === "priorities" && location.hash.startsWith("#goal-")) {
    const url = new URL(location.href);
    url.hash = "#goals";
    history.replaceState(null, "", url);
  }
  openGoal = null;
  openSource = null;
}

function searchTaskSources() {
  clearTimeout(sourceSearchTimer);
  closeFilteredTicket();
  renderGoals();
}

goalFilters.addEventListener("click", (event) => {
  const chip = event.target.closest("button[data-facet], button[data-clear-filters]");
  if (!chip) return;
  if (chip.hasAttribute("data-clear-filters")) {
    clearGoalFilters();
    chip.parentElement.querySelector("button[data-facet]").focus({ preventScroll: true });
  } else {
    const selected = filters[chip.dataset.facet];
    if (selected.has(chip.value)) selected.delete(chip.value);
    else selected.add(chip.value);
    chip.setAttribute("aria-pressed", String(selected.has(chip.value)));
    updateFilterClear();
  }
  closeFilteredTicket();
  renderGoals();
});

taskSourceFilter.elements.namedItem("q").addEventListener("input", () => {
  clearTimeout(sourceSearchTimer);
  sourceSearchTimer = setTimeout(searchTaskSources, 200);
});

arenaWorkspace.addEventListener("input", (event) => {
  const editor = event.target.closest(".issue-editor");
  if (editor && event.target.name === "body") {
    const state = issueState(editor.dataset.issue);
    const field = editor.dataset.mode !== "comment" ? "body" :
      editor.dataset.target === "prompt" ? "promptDraft" : "commentDraft";
    state[field] = event.target.value;
  }
});

document.addEventListener("submit", async (event) => {
  const form = event.target;
  if (form.matches(".issue-editor")) {
    event.preventDefault();
    const state = issueState(form.dataset.issue);
    const action = form.dataset.mode;
    const fields = Object.fromEntries(new FormData(form));
    if (!access.issue_write_session || !state.payload?.issue) return;
    const expected = state.baseline ?? state.payload.issue;
    const send = form.querySelector('button[type="submit"]');
    const feedback = form.querySelector("[data-write-status]");
    send.disabled = true;
    try {
      await request("api/issue-write", { ...fields, action: action === "edit" ? "edit-prompt" : action, source_id: form.dataset.issue,
        ...(action === "edit" ? { expected_body: expected.body } : {}),
        ...(action === "comment" ? { target: form.dataset.target } : {}),
        ...(action === "edit-comment" ? { comment_id: expected.id, expected_body: expected.body } : {}) });
      state.mode = null;
      state.body = undefined;
      if (action === "comment") state[form.dataset.target === "prompt" ? "promptDraft" : "commentDraft"] = undefined;
      state.baseline = null;
      if (action === "edit") state.view = null;
      await loadIssue(form.dataset.issue, 1, true);
      if (action === "edit") renderGoals();
      announce(action === "edit" ? "Prompt updated on GitHub." :
        action === "edit-comment" ? "Comment updated on GitHub." : "Comment posted on GitHub.");
    } catch (error) {
      feedback.textContent = error.message;
    } finally {
      send.disabled = false;
    }
    return;
  }
  if (form === taskSourceFilter) {
    event.preventDefault();
    searchTaskSources();
    return;
  }
  if (form === proposalForm && followUp) {
    event.preventDefault();
    if (!access.issue_writes) return;
    if (!access.issue_write_session) return askForAccess();
    const submit = form.querySelector('[type="submit"]');
    if (submit.disabled) return;
    const draft = followUp;
    const { sourceId, commentId } = draft;
    const fields = Object.fromEntries(new FormData(form));
    const body = [fields.description.trim(), fields.evidence.trim() && `## Checks\n\n${fields.evidence.trim()}`,
      fields.category !== "Physlib contribution" && `Field: ${fields.category}`].filter(Boolean).join("\n\n");
    proposalStatus.hidden = false;
    proposalStatus.textContent = "";
    submit.disabled = true;
    try {
      const created = await request("api/issue-write", {
        action: "create-follow-up", source_id: sourceId, comment_id: commentId, title: fields.title, body
      });
      if (followUp !== draft || !proposal.open) {
        announce(`GitHub issue #${created.number} created.`);
        return;
      }
      const issue = document.createElement("a");
      issue.href = sourceURL(created.url);
      issue.textContent = `View issue #${created.number} ↗`;
      proposalStatus.replaceChildren("Issue created. ", issue);
    } catch (error) {
      if (followUp === draft && proposal.open) {
        proposalStatus.textContent = error.message;
        submit.disabled = false;
      } else {
        announce(error.message);
      }
    }
    return;
  }
  if (form.id !== "proposal-form" && !form.matches(".direction-form, .goal-edit-form")) return;
  event.preventDefault();
  if (mutating || !canWrite()) return;
  const submitter = event.submitter;
  const data = Object.fromEntries(new FormData(form));
  let goalId = form.dataset.goal;
  const sourceId = form.dataset.source;
  const directionId = form.dataset.direction;
  const isGoalEdit = form.matches(".goal-edit-form");
  if (isGoalEdit && inlineEdit?.id !== goalId) return;
  const editField = isGoalEdit ? inlineEdit.field : null;
  if (form === proposalForm) {
    const submit = form.querySelector('[type="submit"]');
    mutating = submit.disabled = true;
    try {
      const board = await request("api/goals", { ...data, queued: false });
      goals = board.goals;
      clearGoalFilters();
      taskSourceFilter.reset();
      proposal.close();
      const url = new URL(location.href);
      url.hash = `#goal-${board.created}`;
      history.pushState(null, "", url);
      applyLocation();
      announce("Ticket created for discussion.");
    } catch (error) {
      proposalStatus.hidden = false;
      proposalStatus.textContent = error.message;
    } finally { mutating = submit.disabled = false; }
    return;
  }

  mutating = true;
  if (submitter) submitter.disabled = true;
  try {
    if (sourceId) {
      const workspace = await request("api/source-goal", { id: sourceId });
      goals = workspace.goals;
      goalId = workspace.created;
      openGoal = goalId;
      openSource = null;
    }
    const board = isGoalEdit
      ? await request("api/goals/edit", { title: inlineEdit.title, description: inlineEdit.description, evidence: inlineEdit.evidence,
        ...data, id: goalId, category: inlineEdit.category, revision: inlineEdit.revision, queued: inlineEdit.queued })
      : directionId ? await request("api/directions/edit", { id: directionId, text: data.text })
        : await request("api/directions", { ...data, goal_id: goalId, question_revision: Number(form.dataset.revision) });
    if (isGoalEdit) inlineEdit = null;
    else {
      if (directionId) editingDirection = null;
      else directionDrafts.delete(goalId);
    }
    goals = board.goals;
    renderGoals();
    if (isGoalEdit) {
      focusTicketEdit(goalId, editField);
    } else {
      document.getElementById("vote-" + (directionId ?? board.created))?.focus({ preventScroll: true });
    }
    announce(isGoalEdit ? "Goal updated." : directionId ? "Comment updated." : "Comment posted.");
  } catch (error) {
    if (isGoalEdit) {
      inlineEdit.error = error.message;
      form.querySelector(".form-note").textContent = error.message;
    } else announce(error.message);
  } finally {
    mutating = false;
    if (submitter) submitter.disabled = false;
  }
});

function goalTitle(id) {
  return goals.find((goal) => goal.id === id)?.title;
}

const globeUI = initGlobe({ request, escape, goalTitle });
const aboutLinks = new Map(Array.from(document.querySelectorAll(".page-editorial-sidebar a"), (link) => [link.hash.slice(1), link]));

function setAboutSection(id) {
  for (const [section, link] of aboutLinks) {
    if (section === id) link.setAttribute("aria-current", "location");
    else link.removeAttribute("aria-current");
  }
}

const aboutObserver = new IntersectionObserver((entries) => {
  if (view !== "about") return;
  const top = entries.filter((entry) => entry.isIntersecting)
    .sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top)[0];
  if (top) setAboutSection(top.target.parentElement.id);
}, { rootMargin: "-72px 0px -60% 0px" });
for (const id of aboutLinks.keys()) aboutObserver.observe(document.getElementById(id).querySelector("header"));

function openFormerDemo() {
  const actual = goals.find((goal) => goal.source_id === "issue-738");
  const url = new URL(location.href);
  openGoal = actual?.id ?? null;
  openSource = null;
  url.hash = actual ? `#goal-${actual.id}` : "#goals";
  history.replaceState(null, "", url);
}

function applyLocation({ focusDiscussion = false } = {}) {
  const previousView = view;
  const previousGoal = openGoal;
  if (location.hash === "#demo-goal" && goals.length) openFormerDemo();
  const fragment = location.hash;
  const record = activityTarget(fragment);
  const page = ticketTarget(fragment);
  const boardAlreadyStarted = Boolean(workerUI);
  const requested = viewFromLocation();
  openGoal = record?.goal ?? page?.goal ?? (fragment.startsWith("#goal-") ? fragment.slice(6) : null);
  if (openGoal) openSource = null;
  if (view !== requested) setView(requested);
  if ((requested === "priorities" || readingView()) && (previousView !== requested || previousGoal !== openGoal || record || requested === "history")) {
    renderGoals();
  }
  if (requested === "about") {
    const targetId = fragment === "#arena-workflow" ? "about-design" : fragment.slice(1);
    setAboutSection(aboutLinks.has(targetId) ? targetId : "about-idea");
  }
  // Activity and shared roadmap links can name records newer than this tab's board.
  // The initial setView already starts this request on a direct visit.
  if (record || (openGoal && !goals.some((goal) => goal.id === openGoal))) {
    if (boardAlreadyStarted && goalFeedState !== "loading") loadGoals();
    return;
  }
  if (page?.kind === "roadmap") scrollToRoadmap(page);
  else if (["ticket", "history"].includes(view) || (requested === "priorities" && openGoal)) focusTicket(openGoal, focusDiscussion);
  else if (fragment === "#goals" && previousGoal && previousView === "priorities") focusTicket(previousGoal);
  else if (fragment === "#goals" && readingView(previousView)) {
    (document.getElementById(`title-${previousGoal}`) ?? goalFilters).focus();
  }
  else if (fragment === "#workers" && document.querySelector("#workers")?.hidden) goalList.scrollIntoView();
  else if (fragment) document.getElementById(fragment === "#arena-workflow" ? "about-design" : fragment.slice(1))?.scrollIntoView();
}

applyLocation();
const accessReady = request("api/access").then(setAccess).catch(() => {});
window.addEventListener("hashchange", applyLocation);
window.addEventListener("popstate", applyLocation);
setInterval(async () => {
  if (view === "splash" || view === "about" || document.hidden || mutating ||
      goalList.contains(document.activeElement) || goalReading.contains(document.activeElement)) return;
  const current = goals;
  try {
    const board = await request("api/board");
    if (mutating || current !== goals || goalList.contains(document.activeElement) || goalReading.contains(document.activeElement) ||
        (goalFeedState === "ready" && JSON.stringify(current) === JSON.stringify(board.goals))) return;
    goals = board.goals;
    goalFeedState = "ready";
    renderGoals();
    if (view === "work" && !document.getElementById("question-activity-records").contains(document.activeElement)) {
      loadQuestionActivity();
    }
  } catch {
    // Keep the last board visible until the next successful refresh.
  }
}, 30_000);
