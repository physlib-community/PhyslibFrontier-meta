import { roadmapText, startRoadmapEditor } from "./roadmap-editor.js?v=2";
import { createArenaProfile } from "./arena-profile.js?v=4";
import { createActivityTicketPicker } from "./issue-picker.js?v=21";
import { createTicketResults, latestDecision } from "./ticket-results.js?v=17";
import { initGlobe } from "./globe.js?v=15";
import { previewRoadmaps, previewSplashProof } from "./preview-roadmaps.js?v=9";
import { createTicketReader, ticketTarget } from "./ticket-reader.js?v=33";
import { observeTicketMath } from "./ticket-math.js?v=2";
import { agentHandoffPreviews, initWorkers, promptWithRoadmap, revisionBriefURL, workerAge } from "./workers-ui.js?v=25";
import { arenaTeamMarkup } from "./arena-team.js?v=10";
import { arenaPoliciesMarkup, frontierGuideMarkup, agentGuideMarkup } from "./arena-guides.js?v=4";
import { createGitHubIssuePanel, isGithubIssue } from "./github-issue-panel.js?v=1";

const homeVariant = new URLSearchParams(location.search).get("home");
const splash = document.querySelector("#arena-splash");
const splashGlobe = splash.querySelector(".arena-splash-globe");
if (homeVariant === "corner") {
  delete splash.dataset.home;
  splashGlobe.hidden = false;
} else if (["atlas", "panorama", "library", "proof", "waves"].includes(homeVariant)) {
  splash.dataset.home = homeVariant;
  const study = splash.querySelector(`.splash-${homeVariant}`);
  splashGlobe.hidden = Boolean(study);
  if (study && homeVariant !== "proof") {
    study.hidden = false;
    if (homeVariant === "library") study.querySelector("img").src = "home-library.svg?v=2";
  }
} else {
  const ripple = splash.querySelector("[data-splash-travelling-ripple]");
  if (ripple) {
    import("./splash-ripple.js?v=8").then(({ initSplashRipple }) => {
      ripple.hidden = false;
      initSplashRipple(ripple);
    }).catch(error => {
      ripple.hidden = true;
      console.error("Could not display the homepage ripple.", error);
    });
  }
}
const goalList = document.querySelector("#goal-list");
const goalReading = document.querySelector("#goal-reading");
const arenaWorkspace = document.querySelector("#arena-workspace");
const teamPage = document.querySelector("#team");
teamPage.innerHTML = arenaTeamMarkup;
const editorialPages = new Map([
  ["arena-policies", document.getElementById("arena-policies")],
  ["frontier-guide", document.getElementById("frontier-guide")],
  ["agent-guide", document.getElementById("agent-guide")],
]);
editorialPages.get("arena-policies").innerHTML = arenaPoliciesMarkup;
editorialPages.get("frontier-guide").innerHTML = frontierGuideMarkup;
editorialPages.get("agent-guide").innerHTML = agentGuideMarkup;
const handoffs = agentHandoffPreviews();
for (const preview of editorialPages.get("agent-guide").querySelectorAll("[data-agent-handoff]")) {
  preview.textContent = handoffs[preview.dataset.agentHandoff];
}
const queueStages = document.querySelector("#queue-stages");
const queueCount = document.querySelector("#queue-count");
const updateActivityPicker = createActivityTicketPicker(document.querySelector("#activity-ticket"), {
  eligible: goal => !goal.source_id && available(goal),
  readOnly,
  checkpoint: goal => ticketCheckpoints(goal).find(step => step.state === "available")?.checkpoint,
  connect: async goal => { if (workerUI && canWrite()) await workerUI.connect(goal, ticketCheckpoints(goal).find(step => step.state === "available")); },
  announce,
});
const proposal = document.querySelector("#proposal-dialog");
const proposalForm = document.querySelector("#proposal-form");
const proposalContext = document.querySelector("#proposal-context");
const proposalStatus = document.querySelector("#proposal-status");
const aiRoadmapDialog = document.querySelector("#ai-roadmap-dialog");
const aiRoadmapForm = document.querySelector("#ai-roadmap-form");
const aiRoadmapPrompt = document.querySelector("#ai-roadmap-prompt");
const aiRoadmapStatus = document.querySelector("#ai-roadmap-status");
let aiRoadmapDraft;
const taskSourceSection = document.querySelector("#task-sources");
const taskSourceFilter = document.querySelector("#task-source-filter");
const goalFilters = document.querySelector("#goal-filters");
const taskSourceResults = document.querySelector("#task-source-results");
observeTicketMath(goalList, goalReading, taskSourceResults);
const taskSourceStatus = document.querySelector("#task-source-status");
const taskSourcePages = document.querySelector("#task-source-pages");
const taskSourcePage = document.querySelector("#task-source-page");
const status = document.querySelector("#status");
const accessDialog = document.querySelector("#access-dialog");
const accessButton = document.querySelector("#github-access");
const prototypeWarning = document.querySelector("[data-prototype-warning]");
const account = document.querySelector("#arena-account");
const profilePage = document.querySelector("#profile-page");
const profile = createArenaProfile(profilePage.firstElementChild, {request, escape, githubProfile, formatDate});
const accessLink = document.querySelector("#github-sign-in");
const arenaDescription = document.querySelector("#arena-description");
const defaultArenaDescription = arenaDescription.textContent;

let openGoal = null;
let openSource = null;
const directionDrafts = new Map();
const activeReplies = new Map();
const replyDrafts = new Map();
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
  ["preview-triatomic-modes", { goal_types: ["established-results"], subjects: ["physics"], folders: ["ClassicalMechanics"] }],
  ["preview-hom-coincidence", { goal_types: ["established-results"], subjects: ["quantum-physics"], folders: ["Optics"] }],
  ["preview-spinor-turn", { goal_types: ["established-results"], subjects: ["quantum-physics"], folders: ["QuantumMechanics"] }],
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
const subfieldLabels = filterGroups.find(({ name }) => name === "subjects").labels;
const proposalMetadata = proposalForm.querySelectorAll("[data-proposal-metadata]");
const followUpMetadata = proposalForm.querySelector("[data-follow-up-only]");

function proposalFacetChips(name, field, selected, required = false) {
  const labels = filterGroups.find(group => group.name === name).labels;
  return [...labels].map(([value, { short, full }]) => `<label class="proposal-chip" title="${escape(full)}">
    <input type="radio" name="${field}" value="${escape(value)}" aria-label="${escape(full)}"${value === selected ? " checked" : ""}${required ? " required" : ""}>
    <span class="filter-chip">${escape(short)}</span>
  </label>`).join("");
}

for (const { name } of filterGroups) {
  const row = proposalForm.querySelector(`[data-proposal-facet="${name}"]`);
  if (!row) continue;
  const field = name === "goal_types" ? "goal_type" : "category";
  row.innerHTML = proposalFacetChips(name, field, undefined, true);
}

function goalFacets(item) {
  const known = researchGoals.get(item.id);
  const subject = subfieldLabels.has(item.category) ? item.category : subjectByCategory.get(item.category);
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

function commentCount(goal) {
  return goal.directions?.filter(comment => !comment.deleted).length;
}

function compareTickets(a, b) {
  const direction = ascending ? 1 : -1;
  if (ticketSortKey === "comments") return direction * (commentCount(a) - commentCount(b));
  if (ticketSortKey === "upvotes") return direction * ((a.upvotes ?? 0) - (b.upvotes ?? 0));
  const first = Date.parse(a.created_at);
  const second = Date.parse(b.created_at);
  if (Number.isNaN(first)) return Number.isNaN(second) ? 0 : 1;
  if (Number.isNaN(second)) return -1;
  return direction * (first - second);
}

let view;
let appliedLocation;
let workerUI;
let mutating = false;
let toastTimeout;
let access = { required: false, allowed: false };
let taskSources = [];
let renderedTaskSources = "";
let taskSourceOffset = 0;
let taskSourceNext = null;
let taskSourceBack = [];
let taskSourceCall = 0;
let sourceSearchTimer;
let workersByGoal = new Map();
let workerEvents = [];
let checkpointFeed = {};
let githubAssigned = [];
let githubSources = {};
let githubAssignmentState = "loading";
let workerFeedState = "loading";
let workerReviewVersion = 0;
let workerReadVersion = 0;
let goalFeedState = "loading";
let goalPipelineDirty = false;
let boardRead = 0;
let boardLoading = false;
let boardPaintPending = false;
let lastQueueMarkup = "";
let editingDirection = null;
let inlineEdit = null;
let inlineHistory = null;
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
  const count = isGithubIssue(sourceId) ? metadata?.comments : commentCount(item);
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
        ${!open && task.summary ? `<p class="goal-summary">${escape(githubIssuePanel.currentPrompt(task.id) ?? task.summary)}</p>` : ""}
        ${questionMeta(task, true)}
      </div></div>
      <div class="goal-details" id="source-details-${id}" ${open ? "" : "hidden"}>${open ? `
        ${taskByline(task, true)}
        ${githubIssuePanel.promptMarkup(task.id, "", task.summary)}
        ${githubIssuePanel.panelMarkup(task.id)}` : ""}
      </div></article></li>`;
  }).join("");
  if (renderedTaskSources !== markup) {
    taskSourceResults.innerHTML = markup;
    renderedTaskSources = markup;
  }
  renderSourceAuthors();
  githubIssuePanel.refresh();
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

document.addEventListener("input", ({ target }) => {
  const key = target.dataset.roadmapField;
  if (key) {
    const editor = inlineEdit?.roadmapEditor;
    if (!editor) return;
    editor.values[key] = target.value;
    const text = roadmapText(editor);
    target.form.elements.roadmap.value = text;
    inlineEdit.roadmap = text;
    target.form.querySelector("[data-roadmap-start]").setCustomValidity("");
  }
});

function openDraft(sourceId, comment) {
  proposalForm.reset();
  followUp = comment ? { sourceId, commentId: comment.id } : null;
  proposal.querySelector("h2").textContent = followUp ? "Draft a follow-up issue" : "propose a ticket";
  document.querySelector("#proposal-description-label").textContent = followUp ? "Prompt" : "Proposal";
  for (const fieldset of proposalMetadata) fieldset.hidden = fieldset.disabled = Boolean(followUp);
  followUpMetadata.hidden = followUpMetadata.disabled = !followUp;
  const original = proposalContext.querySelector("a");
  proposalContext.hidden = !followUp;
  proposalStatus.hidden = true;
  proposalStatus.replaceChildren();
  const submit = proposalForm.querySelector('[type="submit"]');
  if (followUp) {
    submit.textContent = access.issue_writes && !access.issue_write_session ? "Sign in with GitHub" : "Create GitHub issue";
  } else submit.textContent = "Post proposal";
  submit.disabled = Boolean(followUp && !access.issue_writes);
  if (followUp) {
    const goal = goals.find((entry) => entry.source_id === sourceId);
    const field = followUpMetadata.querySelector('[name="category"]');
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

function openRoadmapDraft(goal) {
  if (aiRoadmapDialog.open) return;
  aiRoadmapDraft = goal;
  aiRoadmapForm.reset();
  aiRoadmapStatus.textContent = "";
  aiRoadmapPrompt.hidden = true;
  const url = new URL(revisionBriefURL(goal));
  url.searchParams.set("view", "roadmap");
  document.querySelector("#ai-roadmap-prompt-link").href = url.href;
  aiRoadmapDialog.showModal();
}

async function copyRoadmapPrompt(button) {
  const draft = aiRoadmapDraft;
  const current = () => aiRoadmapDialog.open && aiRoadmapDraft === draft;
  button.disabled = true;
  try {
    const response = await fetch(document.querySelector("#ai-roadmap-prompt-link").href);
    if (!response.ok) throw new Error("The prompt could not load. Try again.");
    const text = await response.text();
    if (!current()) return;
    try {
      await navigator.clipboard.writeText(text);
      if (!current()) return;
      aiRoadmapStatus.textContent = "Prompt copied. Paste it into your AI assistant.";
      button.focus();
    } catch {
      if (!current()) return;
      aiRoadmapPrompt.value = text;
      aiRoadmapPrompt.hidden = false;
      aiRoadmapPrompt.focus();
      aiRoadmapPrompt.select();
      aiRoadmapStatus.textContent = "Copy the selected prompt into your AI assistant.";
    }
  } catch (error) {
    if (current()) aiRoadmapStatus.textContent = error.message;
  } finally {
    button.disabled = false;
  }
}

aiRoadmapDialog.addEventListener("close", () => { if (!aiRoadmapDialog.open) aiRoadmapDraft = undefined; });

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

function openHistoryView(hash) {
  const destination = new URL(location.href);
  destination.hash = hash;
  if (destination.href === location.href) return;
  const returnTo = location.href;
  const position = [window.scrollX, window.scrollY];
  history.replaceState({ ...history.state, arenaHistoryPosition: position }, "");
  history.pushState({ arenaHistoryBack: returnTo }, "", destination);
  applyLocation();
}

function focusTicket(id, discussion = false) {
  const target = (view === "history" && goalReading.querySelector("#history-title")) ||
    (discussion && document.getElementById(`discussion-${id}`)) ||
    document.getElementById(`ticket-title-${id}`) || document.getElementById(`title-${id}`);
  target?.focus({ preventScroll: true });
  if (readingView() && !discussion) goalReading.scrollIntoView();
  else target?.scrollIntoView({ block: "nearest" });
}

function scrollToActivityRecord() {
  const record = activityTarget();
  if (!record) return;
  const page = goalReading.querySelector(`[data-ticket-id="${CSS.escape(record.goal)}"]`);
  if (record.kind === "revision") {
    focusTicket(record.goal);
    return;
  }
  const target = document.getElementById("comment-" + record.target);
  if (target && page?.contains(target)) {
    target.dataset.activityTarget = "";
    const focusTarget = target.querySelector("summary") ?? target;
    if (focusTarget === target) target.tabIndex = -1;
    focusTarget.focus({ preventScroll: true });
    target.scrollIntoView();
  } else {
    const notice = page?.querySelector(".discussion-notice");
    if (notice) {
      notice.hidden = false;
      notice.textContent = "This comment is unavailable.";
    }
    focusTicket(record.goal, true);
  }
}

function viewForHash(hash) {
  const record = activityTarget(hash);
  const page = ticketTarget(hash);
  if (page) return page.kind === "discussion" ? "ticket" : page.kind;
  if (record?.kind === "revision") return "history";
  if (record) return "ticket";
  if (["#about", "#about-idea", "#about-design", "#about-implementation", "#arena-workflow"].includes(hash)) return "about";
  if (["#team", "#team-maintainers", "#team-contributors", "#team-contact", "#team-get-involved"].includes(hash)) return "team";
  const target = document.getElementById(hash.slice(1));
  const editorial = target?.closest("main");
  if (editorialPages.has(editorial?.id)) return editorial.id;
  if (hash.startsWith("#goal-") || ["#goals", "#workers", "#task-sources", "#demo-goal"].includes(hash)) return "priorities";
  if (["#activity", "#globe"].includes(hash)) return "work";
  if (/^#profile(?:\/(?:tasks|assignments|reviews|approvals))?$/.test(hash)) return "profile";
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

// Keep contributors recognizable across tickets, discussions, history, and claims.
const sampleAvatarHues = new Map([
  ["affine-notes", 325], ["bundle-sieve", 245], ["character-loom", 45],
  ["cut-check", 110], ["entropy-index", 170], ["mode-ledger", 205],
  ["packet-ledger", 15], ["projection-notes", 145], ["shear-integral", 75],
  ["spin-frame", 295], ["spring-index", 350], ["trace-pencil", 270],
]);

function sampleAvatar(login, labelled = false) {
  let pattern = 2166136261;
  for (const letter of login) pattern = Math.imul(pattern ^ letter.charCodeAt(0), 16777619);
  const pixels = [];
  // Mirror a stable five-by-five identicon so the same illustrative person is recognizable everywhere.
  for (let row = 0; row < 5; row++) {
    for (let col = 0; col < 5; col++) {
      if (pattern & (1 << (row * 3 + Math.min(col, 4 - col)))) pixels.push(`M${col + 1} ${row + 1}h1v1h-1z`);
    }
  }
  const label = labelled ? `role="img" aria-label="${escape(login)}"` : 'aria-hidden="true"';
  const hue = sampleAvatarHues.get(login) ?? (pattern >>> 0) % 360;
  return `<svg class="sample-avatar" color="oklch(var(--sample-avatar-lightness) .14 ${hue})" viewBox="0 0 7 7" ${label} focusable="false"><path fill="currentColor" d="${pixels.join("")}"/></svg>`;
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

function issueSurface() {
  return view === "ticket" ? goalReading : taskSourceSection;
}

const githubIssuePanel = createGitHubIssuePanel(arenaWorkspace, {
  request,
  getAccess: () => access,
  getSource: id => githubSources[id],
  getSurface: issueSurface,
  onLifecycleChange: id => {
    if (!goals.some(goal => goal.source_id === id && goal.queued)) return false;
    renderGoals();
    return true;
  },
  onPromptSaved: renderGoals,
  onDraftFollowUp: openDraft,
  announce, escape, formatDate, githubProfile, siteChevron, sourceURL,
});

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

function goalDetails(goal, { inline = false } = {}) {
  const id = escape(goal.id);
  if (isGithubIssue(goal.source_id)) return `<div class="goal-details" id="details-${id}">
    ${taskByline(goal)}
    ${githubIssuePanel.promptMarkup(goal.source_id, goal.description)}
    ${goal.queued ? `<div class="goal-brief-action"><button class="button button--blue-dark" type="button" data-action="volunteer-agent" data-id="${id}"${available(goal) ? "" : " hidden"}>Volunteer your agent</button><a href="#workers">View claims and progress</a></div>` : ""}
    ${githubIssuePanel.panelMarkup(goal.source_id)}
  </div>`;
  const reply = replyDrafts.get(activeReplies.get(goal.id));
  const draft = directionDrafts.get(goal.id);
  return ticketReader.discussion(goal, { inline, draft, reply, editingDirection, readOnly: readOnly(),
    proposal: goalPipelineStatus(goal) === "proposal" });
}

function goalWorkers(goal) {
  return (workersByGoal.get(goal.id) ?? []).filter(worker => worker.online || (worker.sample_run_in_progress && worker.revision === goal.revision) ||
    (worker.revision === goal.revision && worker.status === "evidence-ready" && !latestDecision(worker)));
}

function upstreamAssignment(goal) {
  return githubAssigned.find((issue) => issue.source_id === goal.source_id);
}

function ticketCheckpoints(goal) {
  const snapshot = checkpointFeed[goal.id];
  return snapshot?.revision === goal.revision ? snapshot.steps : goal.checkpoints ?? [];
}

function resultAccepted(goal) {
  const checkpoints = ticketCheckpoints(goal);
  if (checkpoints.length) return checkpoints.every(step => step.state === "accepted");
  return (workersByGoal.get(goal.id) ?? []).some(worker =>
    worker.revision === goal.revision && worker.checkpoint == null && latestDecision(worker) === "accept");
}

function goalPipelineStatus(goal) {
  if (resultAccepted(goal)) return "done";
  const sourceId = goal.source_id ?? (isGithubIssue(goal.id) ? goal.id : null);
  if (githubIssuePanel.isCompleted(sourceId)) return "done";
  const issueStatus = githubIssuePanel.lifecycle(sourceId);
  if (issueStatus === "resolved") return "";
  const checkpoints = ticketCheckpoints(goal);
  if (goal.queued && checkpoints.some(step => ["accepted", "pending-review", "in-progress"].includes(step.state))) return "in-progress";
  const workers = goalWorkers(goal);
  if (issueStatus || goal.assignees?.length || githubSources[sourceId]?.assignees?.length ||
      upstreamAssignment({ source_id: sourceId }) || workers.length) return "in-progress";
  if (goal.queued) return "queued";
  return (goal.can_draft ?? (isFrontierGoal(goal) && !goal.roadmap?.trim() && !goal.review_submitted_at)) ? "proposal" : "draft";
}

function available(goal) {
  const checkpoints = ticketCheckpoints(goal);
  if (checkpoints.length) return goal.queued && goalFeedState === "ready" && workerFeedState === "ready"
    && checkpoints.some(step => step.state === "available");
  return goal.queued && !resultAccepted(goal) && goalFeedState === "ready" && workerFeedState === "ready" &&
    (!isGithubIssue(goal.source_id) || githubAssignmentState === "ready") && !githubIssuePanel.lifecycle(goal.source_id) &&
    goalWorkers(goal).length === 0 && !upstreamAssignment(goal);
}

function editable(goal) {
  if (isFrontierGoal(goal)) return goalPipelineStatus(goal) === "proposal" ? Boolean(goal.can_edit) : Boolean(goal.can_edit_draft);
  if (goal.approval_required) return Boolean(goal.can_edit);
  return goal.can_manage_queue || (!goal.queued && goal.can_edit) || available(goal);
}

function isFrontierGoal(goal) {
  return !goal.source_id && goal.issue_number == null && !goal.source_workspace;
}

function queueGroups() {
  const groups = { waiting: [], claimed: [] };
  for (const goal of rank(goals)) {
    if ((!isFrontierGoal(goal) && (view === "work" || goal.id !== openGoal)) || resultAccepted(goal)) continue;
    const issueStatus = githubIssuePanel.lifecycle(goal.source_id);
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
  const upstreamReady = githubAssignmentState === "ready" || !groups.claimed.some((goal) => isGithubIssue(goal.source_id)) &&
    !groups.waiting.some((goal) => isGithubIssue(goal.source_id));
  const claimable = ready ? rank([...groups.waiting, ...groups.claimed]).filter(available) : [];
  const chosen = claimable.find((goal) => goal.id === openGoal) ?? claimable[0];
  const focused = document.activeElement;
  const queueScroll = queueStages.querySelector("#queue-order")?.scrollTop ?? 0;
  const previewSize = 4;
  const goalLink = (goal, body, current = false) => `<a class="queue-card-link" href="#goal-${escape(goal.id)}"
    data-queue-focus="${escape(goal.id)}"${current ? ' aria-current="true"' : ""}>${body}</a>`;
  const claimFromGoal = (goal) => {
    const pr = githubIssuePanel.activePR(goal.source_id);
    const workers = goalWorkers(goal);
    const worker = workers.find(entry => entry.online) ?? workers[0];
    const upstream = upstreamAssignment(goal);
    const assignees = upstream?.assignees ?? githubIssuePanel.assignees(goal.source_id) ?? [];
    const owner = worker ? worker.owner_github : assignees[0] || pr?.author;
    const status = pr ? (pr.draft ? "Draft PR" : "In review")
      : worker ? workerStatus[worker.status] ?? worker.status : "Assigned on GitHub";
    const description = [worker?.name || owner, status].filter(Boolean).join(" · ");
    const title = `<span class="queue-title">${escape(goal.title)}</span>`;
    const href = sourceURL(pr?.url) || (worker?.status === "evidence-ready" && !isGithubIssue(goal.source_id)
      ? `#roadmap/${encodeURIComponent(goal.id)}/results` : `#goal-${goal.id}`);
    return { title, href, owner, sampleOwner: worker?.sample_owner, description, time: pr?.created_at ?? worker?.claimed_at ?? upstream?.claimed_at };
  };
  const claims = groups.claimed.map(claimFromGoal);
  claims.sort((a, b) => (Date.parse(b.time) || 0) - (Date.parse(a.time) || 0));
  const queueMessage = goalFeedState === "error" ? "Couldn’t load queued tickets." :
    workerFeedState === "error" ? "Couldn’t refresh agent claims." : "Checking the queue…";
  if (view === "work") {
    const nativeTickets = claimable.filter(goal => !goal.source_id);
    updateActivityPicker(nativeTickets, nativeTickets.length ? "" : ready ? "No tasks are waiting for an agent." : queueMessage);
  }
  const upstreamMessage = githubAssignmentState === "loading" ? "Checking GitHub assignments…" :
    githubAssignmentState === "stale" ? "Showing the last available GitHub assignments." : "GitHub assignments are unavailable.";
  const claimMessage = ready ? (upstreamReady ? "" : upstreamMessage) :
    claims.length ? "Showing the last available claims." : "Current claims are unavailable.";
  queueCount.textContent = ready ? String(groups.waiting.length) : "";
  const claimed = `<section class="queue-stage" id="workers" aria-labelledby="queue-claims-title">
    <div class="panel-heading queue-stage-heading"><h3 id="queue-claims-title">Claimed</h3><span class="queue-count">${ready && upstreamReady ? claims.length : ""}</span></div>
    ${claimMessage && !loading ? `<p role="status">${claimMessage}</p>` : ""}
    ${claims.length ? `<ul>${claims.map(({ title, href, owner, sampleOwner, description, time }) => `<li>
      <a class="queue-card-link queue-claim-line" href="${escape(href)}" title="${escape(description)}">
        ${owner ? `<img class="queue-owner" alt="${escape(owner)}" src="https://avatars.githubusercontent.com/${encodeURIComponent(owner)}?s=40">` :
          sampleOwner ? sampleAvatar(sampleOwner, true) : '<span aria-hidden="true"></span>'}
        ${title}
        <span class="sr-only">${escape(description)}</span>
        ${time ? `<time datetime="${escape(time)}" title="${escape(formatDate(time))}"></time>` : ""}
      </a>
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
      <button type="button" class="button button--blue-dark" data-action="volunteer-agent" data-queue-focus="copy"
        ${chosen ? `data-id="${escape(chosen.id)}" aria-label="Volunteer your agent: ${escape(chosen.title)}"` : "disabled"}>Volunteer your agent</button></div>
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
  renderSourceAuthors();
}

function refreshGoalPipeline() {
  return goalPipelineDirty && view === "priorities" && paintBoardUpdate();
}

function readingView(mode = view) {
  return ["ticket", "roadmap", "history"].includes(mode);
}

const ticketReader = createTicketReader(goalReading, {
  escape, sourceURL, formatDate, githubProfile, sampleAvatar, siteChevron, request,
  pipelineStatusLabels, goalPipelineStatus, editable, openHistoryView, revisionBriefURL,
  goalTypeLabels: filterGroups.find(({ name }) => name === "goal_types").labels,
  getRoadmapProgress: goal => {
    const steps = ticketCheckpoints(goal);
    return steps.length ? { completed_steps: steps.filter(step => step.state === "accepted").length, total_steps: steps.length }
      : goalWorkers(goal).find(worker => worker.revision === goal.revision && worker.completed_steps != null);
  },
  getTicketVolunteers: goal => [
    ...(goal.draft_contributors ?? []),
    ...(workersByGoal.get(goal.id) ?? []).filter(worker => worker.claimed_at)
      .map(worker => ({ author_login: worker.owner_github, sample_author: worker.sample_owner })),
  ],
});

const ticketResults = createTicketResults(goalReading, {
  escape, sourceURL, githubProfile, formatDate, request, revisionBriefURL,
  onDecision: feed => {
    workerReviewVersion++;
    updateGoalWorkers(feed.workers, { events: feed.events, checkpoints: feed.checkpoints, githubAssignmentState });
    loadGoals({ background: true });
  },
});

function renderGoalReading() {
  const goal = goals.find(({ id }) => id === openGoal);
  const issue = goal && isGithubIssue(goal.source_id);
  if (goal && view !== "history" && goalPipelineStatus(goal) === "proposal") {
    history.replaceState(null, "", `#goal-${goal.id}`);
    applyLocation();
    return;
  }
  const reading = ticketReader.render({
    goal, issue, view, goalFeedState, readOnly: readOnly(),
    historyBack: history.state?.arenaHistoryBack,
    signInToEdit: !access.allowed && Boolean(access.sign_in),
    edit: inlineEdit && inlineEdit.id === goal?.id && inlineEdit.field !== "proposal" ? inlineEdit : null,
    page: ticketTarget(), record: activityTarget(),
    details: goal && (view !== "history" || issue) ? goalDetails(goal) : "",
    metadata: issue ? questionMeta(goal) + voteControls(goal, "goal") : "",
  });
  if (goal) refreshTicketStatus(goal);
  if (issue) githubIssuePanel.refresh();
  return reading;
}

function refreshTicketStatus(goal) {
  const stage = goalPipelineStatus(goal);
  ticketReader.refreshReview(goal, { readOnly: readOnly() });
  const edit = goalReading.querySelector('[data-action="edit-ticket"]');
  if (edit && !readOnly() && (access.allowed || !access.sign_in)) {
    edit.disabled = !editable(goal);
    edit.title = edit.disabled ? "You do not have permission to edit this ticket." : "Edit the current ticket";
  }
  ticketResults.refresh(goal, workersByGoal.get(goal.id) || [], readOnly(), {
    stage, events: workerEvents, feedState: workerFeedState, checkpoints: ticketCheckpoints(goal),
  });
  const section = goalReading.querySelector(".ticket-results");
  const actions = section?.querySelector("[data-status-actions]");
  if (!actions) return;
  const id = escape(goal.id);
  const canVolunteer = stage === "queued" && available(goal) && !ticketCheckpoints(goal).length;
  const upvoted = goal.vote === 1 || goal.voted;
  const markup = [
    canVolunteer ? `<button type="button" class="button button--blue-dark" id="volunteer-${id}" data-action="volunteer-agent" data-id="${id}">Volunteer your agent</button>` : "",
    stage === "proposal" && !readOnly() ? `<button type="button" class="button" id="proposal-upvote-${id}" data-action="vote" data-kind="goal" data-id="${id}" data-vote-value="1" aria-pressed="${Boolean(upvoted)}">Upvote <span>${escape(goal.upvotes)}</span></button>` : "",
    stage === "draft" && !goal.approval_required && goal.can_manage_queue && !readOnly()
      ? `<button type="button" class="button button--blue-dark" data-action="toggle-goal-queue" data-id="${id}" data-revision="${goal.revision}" data-queued="true">Queue</button>` : "",
  ].join("");
  if (actions.innerHTML === markup) return;
  const focused = actions.contains(document.activeElement) ? document.activeElement.id : "";
  actions.innerHTML = markup;
  if (focused) (document.getElementById(focused) ?? section.querySelector("h2"))?.focus({ preventScroll: true });
}

function updateGoalWorkers(workers, { error = false, events, checkpoints, githubAssigned: assignments, githubSources: sources, githubAssignmentState: upstreamState } = {}) {
  workerFeedState = error ? "error" : "ready";
  if (!error) {
    const previous = goals.map(goalPipelineStatus);
    if (Array.isArray(assignments)) githubAssigned = assignments;
    if (sources) githubSources = sources;
    githubAssignmentState = upstreamState ?? "unavailable";
    if (Array.isArray(events)) workerEvents = events;
    if (checkpoints) checkpointFeed = checkpoints;
    workersByGoal = new Map();
    for (const worker of workers) {
      const rows = workersByGoal.get(worker.goal_id) ?? [];
      rows.push(worker);
      workersByGoal.set(worker.goal_id, rows);
    }
    goalPipelineDirty ||= goals.some((goal, index) => goalPipelineStatus(goal) !== previous[index]);
  }
  if (readingView()) {
    const goal = goals.find(({ id }) => id === openGoal);
    if (goal) {
      refreshTicketStatus(goal);
      ticketReader.refreshProgress(goal);
    }
  }
  if (!refreshGoalPipeline()) renderQueue();
}

function renderGoals() {
  goalPipelineDirty = false;
  boardPaintPending = false;
  if (readingView()) {
    goalList.replaceChildren();
    const reading = renderGoalReading();
    renderQueue();
    return reading;
  }
  goalReading.replaceChildren();
  const previousHistory = goalList.querySelector("[data-goal-history]");
  const query = taskSourceFilter.elements.namedItem("q").value.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const native = goals.filter(isFrontierGoal);
  const published = native.filter((goal) => {
    const statusLabel = pipelineStatusLabels.get(goalPipelineStatus(goal))?.short;
    const text = [goal.title, goal.category, goal.description, goal.evidence, statusLabel, ...goal.directions.map((entry) => entry.text)].join(" ").toLowerCase();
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
    const nativeEntry = expanded && isFrontierGoal(goal);
    const proposal = goalPipelineStatus(goal) === "proposal";
    const canEdit = !readOnly() && (editable(goal) || (!access.allowed && access.sign_in));
    const historyOpen = expanded && proposal && inlineHistory === goal.id;
    const editing = expanded && proposal && !historyOpen && inlineEdit?.id === goal.id && inlineEdit.field === "proposal";
    const previewing = !editing && !historyOpen;
    const reference = nativeEntry && previewing && sourceURL(goal.source?.url);
    return `<article class="goal${expanded ? " goal-open" : ""}" id="goal-${id}" data-ticket-id="${id}">
      <div class="goal-row" data-open-goal="${id}">
        <div class="goal-vote">${voteControls(goal, "goal")}</div>
        <div class="goal-copy">
          <div class="goal-title-row">
            <h3><button class="goal-title" id="title-${id}" type="button" data-action="toggle-inline-goal" data-id="${id}"
              aria-expanded="${expanded}" aria-controls="details-${id}">${escape(goal.title)}</button></h3>
            ${nativeEntry && proposal ? `<span class="goal-question-actions prompt-tools">
              ${previewing ? `
                ${canEdit ? `<button type="button" class="text-button" id="edit-proposal-${id}" data-action="edit-proposal" data-id="${id}">Edit</button>` : ""}
                <button type="button" class="text-button" id="history-proposal-${id}" data-action="proposal-history" data-id="${id}">View history</button>`
                : `<button type="button" class="text-button" id="back-to-proposal-${id}" data-action="back-to-proposal" data-id="${id}"><span aria-hidden="true">←</span> Back to ticket</button>`}
            </span>` : ""}
          </div>
          ${historyOpen ? `<section class="goal-inline-history" data-goal-history="${id}" data-revision="${goal.revision}" aria-label="Proposal edit history"></section>`
            : editing ? `<form class="goal-edit-form proposal-edit-form" data-goal="${id}">
            <label>Ticket title <input name="title" maxlength="160" value="${escape(inlineEdit.title)}" required></label>
            <fieldset class="proposal-facet"><legend>Goal type</legend>
              <div class="site-filter-row">${proposalFacetChips("goal_types", "goal_type", inlineEdit.goal_type)}</div>
            </fieldset>
            <fieldset class="proposal-facet"><legend>Subfield</legend>
              <div class="site-filter-row">${proposalFacetChips("subjects", "category", inlineEdit.category)}</div>
            </fieldset>
            <label>Proposal <textarea name="description" maxlength="2500" rows="4" required>${escape(inlineEdit.description)}</textarea></label>
            <p class="form-note" role="status">${escape(inlineEdit.error)}</p>
            <button type="submit" class="button button--blue-dark">Save changes</button>
          </form>` : goal.description ? `<p class="goal-summary">${escape(goal.description)}</p>` : ""}
          ${reference ? `<p class="goal-reference"><a href="${escape(reference)}">${escape(goal.source.label || "Source")} ↗</a></p>` : ""}
          ${previewing ? questionMeta(goal) : ""}
        </div>
      </div>
      ${expanded && previewing ? goalDetails(goal, { inline: true }) : `<div id="details-${id}" hidden></div>`}
    </article>`;
  }
  goalList.innerHTML = published.length ? `<div class="prompt-list">${published.map(card).join("")}</div>` : `<p class="goal-list-empty">${native.length ? "No tickets match these filters." : "No tickets yet."}</p>`;
  const historySlot = goalList.querySelector("[data-goal-history]");
  if (historySlot) {
    if (previousHistory?.dataset.goalHistory === historySlot.dataset.goalHistory && previousHistory.dataset.revision === historySlot.dataset.revision) {
      historySlot.replaceWith(previousHistory);
    } else {
      ticketReader.renderInlineHistory(historySlot, historySlot.dataset.goalHistory);
    }
  }
  taskSourceResults.replaceChildren();
  updateGoalListView();
  renderQueue();
  if (isGithubIssue(selected?.source_id)) githubIssuePanel.refresh();
}

function formatDate(value) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "" : dateFormat.format(date);
}

function editInPlace(goal) {
  inlineEdit = { ...goal, roadmapEditor: startRoadmapEditor(goal.roadmap || "", previewRoadmaps[goal.id]) };
  openGoal = goal.id;
  openSource = null;
  renderGoals();
  document.getElementById(`edit-ticket-${goal.id}`)?.elements.description.focus();
}

function focusTicketEdit(id) {
  (document.getElementById(`edit-proposal-${id}`) ??
    goalReading.querySelector(`[data-action="edit-ticket"][data-id="${CSS.escape(id)}"]`))?.focus();
}

function setView(mode) {
  const previous = view;
  view = mode;
  const splash = view === "splash";
  const about = view === "about";
  const team = view === "team";
  const editorial = editorialPages.get(view);
  const working = view === "work";
  const reading = readingView();
  document.body.dataset.view = view;
  if (!reading) document.title = "Physlib Arena";
  document.querySelector("#arena-splash").hidden = !splash;
  arenaWorkspace.hidden = splash || about || team || Boolean(editorial) || view === "profile";
  profilePage.hidden = view !== "profile";
  if (previous === "profile" && view !== "profile") profile.clear();
  document.querySelector("#about").hidden = !about;
  teamPage.hidden = !team;
  for (const page of editorialPages.values()) page.hidden = page !== editorial;
  for (const link of document.querySelectorAll("[data-arena-view]")) {
    if (link.dataset.arenaView === (reading ? "priorities" : view)) link.setAttribute("aria-current", "location");
    else link.removeAttribute("aria-current");
  }
  if (view === "profile") {
    document.title = "Your profile · Physlib Arena";
    return;
  }
  if (splash) {
    if (previous) document.getElementById("arena-splash-title").focus({ preventScroll: true });
    return;
  }
  if (about) {
    if (previous && location.hash === "#about") document.getElementById("arena-about-title").focus({ preventScroll: true });
    return;
  }
  if (team) {
    document.title = "Physlib Arena Team";
    if (previous && location.hash === "#team") document.getElementById("arena-team-title").focus({ preventScroll: true });
    return;
  }
  if (editorial) {
    const heading = editorial.querySelector("h1");
    document.title = `${heading.textContent} · Physlib Arena`;
    if (previous && location.hash === `#${view}`) heading.focus({ preventScroll: true });
    return;
  }
  document.querySelector("#goals").hidden = reading;
  document.querySelector("#goal-workspace").hidden = working || reading;
  goalReading.hidden = !reading;
  goalFilters.hidden = working || reading;
  document.querySelector("#activity-content").hidden = !working;
  document.querySelector("#add-goal").hidden = working || reading;
  const title = document.querySelector("#arena-workspace-title");
  title.textContent = working ? "Activity" : "Goals";
  updateArenaDescription();
  if (!workerUI) {
    workerUI = initWorkers({
      request: requestWorkers, formatDate, announce,
      onUpdate: (workers, details) => {
        if (workerReadVersion === workerReviewVersion) updateGoalWorkers(workers, details);
      },
    });
    loadGoals();
  }
  if (working) {
    globeUI.show();
    renderQueue();
  }
  if ((previous === "splash" || previous === "about") && view === "priorities") {
    goalFilters.focus({ preventScroll: true });
  }
}

function readOnly() {
  return access.read_only ?? (access.required && !access.allowed && !access.sign_in);
}

function updateArenaDescription() {
  if (view === "work") {
    arenaDescription.textContent = "Follow Physlib Frontier tickets, agent reports, and reviews.";
  } else {
    arenaDescription.textContent = view === "priorities" && readOnly()
      ? "Browse tickets, read their discussions, and copy prompts in this read-only preview."
      : defaultArenaDescription;
  }
}

function setAccess(next) {
  const wasReadOnly = readOnly();
  const couldWrite = access.allowed;
  access = next;
  if (prototypeWarning) prototypeWarning.hidden = !access.sample_data;
  if (homeVariant === "proof") {
    const figure = splash.querySelector(".splash-proof");
    figure.hidden = !access.sample_data;
    if (access.sample_data) {
      figure.querySelector("figcaption").textContent = previewSplashProof.title;
      const equation = figure.querySelector(".splash-equation");
      equation.textContent = previewSplashProof.equation;
      equation.setAttribute("aria-label", previewSplashProof.equationLabel);
      figure.querySelector("code").textContent = previewSplashProof.lean;
    }
  }
  accessButton.hidden = Boolean(access.user);
  account.hidden = !access.user;
  if (view === "profile") profile.show(access);
  const preview = readOnly();
  for (const paragraph of document.querySelectorAll("[data-about-access]")) {
    paragraph.hidden = paragraph.dataset.aboutAccess !== (preview ? "preview" : "writable");
  }
  updateArenaDescription();
  if (preview) accessButton.title = "This Arena preview is read-only.";
  else accessButton.removeAttribute("title");
  if (goalFeedState === "ready" && preview !== wasReadOnly) renderGoals();
  else if (view === "work" && access.allowed !== couldWrite) renderQueue();
}

function askForAccess({ retry = false } = {}) {
  const configured = access.required && Boolean(access.sign_in);
  const explanation = document.querySelector("#access-description");
  if (configured) {
    explanation.textContent = retry ? "GitHub sign-in did not complete. Try again to continue." :
      "Use your GitHub account to vote, comment, edit a prompt, or connect an agent.";
  } else {
    explanation.textContent = readOnly() ? "This Arena preview is read-only." : "GitHub sign-in is unavailable in this preview.";
  }
  accessLink.hidden = !configured;
  if (configured) {
    const url = new URL(access.sign_in, location.href);
    const goalId = document.activeElement?.closest("[data-ticket-id]")?.dataset.ticketId ?? openGoal;
    const destination = ticketTarget() ? location.hash : goalId ? `#goal-${goalId}` : location.hash;
    url.searchParams.set("return", view === "about" ? "#goals" : (destination || "#goals"));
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

function paintBoardUpdate() {
  if (mutating || goalFeedState !== "ready" || !isBoardView()) return false;
  if (view === "work") {
    renderQueue();
    boardPaintPending = false;
    return true;
  }
  const container = readingView() ? goalReading : goalList;
  const focused = container.contains(document.activeElement) ? document.activeElement : null;
  if (focused && (!focused.id || focused.closest("form, [data-ticket-review]"))) {
    if (readingView()) {
      const goal = goals.find(({ id }) => id === openGoal);
      if (goal) {
        refreshTicketStatus(goal);
        ticketReader.refreshProgress(goal);
      }
    }
    renderQueue();
    boardPaintPending = true;
    return true;
  }
  renderGoals();
  if (focused) {
    const next = document.getElementById(focused.id);
    (next && !next.disabled && !next.hidden ? next : readingView() ? goalReading.querySelector("h1") : goalFilters)
      ?.focus({ preventScroll: true });
  }
  return true;
}

async function loadGoals({ background = false } = {}) {
  if (mutating || (background && boardLoading)) return;
  const read = ++boardRead;
  const previous = goals;
  const initialLocation = location.href;
  const needsInlineFocus = goalFeedState !== "ready" || !goals.some((goal) => goal.id === openGoal);
  boardLoading = true;
  if (!background && goalFeedState === "error") {
    goalFeedState = "loading";
    renderQueue();
  }
  await accessReady;
  const session = access;
  const reviewVersion = workerReviewVersion;
  const current = () => read === boardRead && previous === goals && !mutating && session === access &&
    reviewVersion === workerReviewVersion;
  try {
    const board = await request("api/board");
    if (!current()) return;
    const changed = goalFeedState !== "ready" || JSON.stringify(previous) !== JSON.stringify(board.goals);
    const passive = background || location.href !== initialLocation;
    if (passive && !changed) {
      if (boardPaintPending) paintBoardUpdate();
      return;
    }
    goals = board.goals;
    goalFeedState = "ready";
    if (passive) {
      const changedTicket = !readingView() || JSON.stringify(previous.find(({ id }) => id === openGoal)) !==
        JSON.stringify(goals.find(({ id }) => id === openGoal));
      if (changedTicket || boardPaintPending) paintBoardUpdate();
      else renderQueue();
      return;
    }
    if (location.hash === "#demo-goal") {
      openFormerDemo();
      setView(viewFromLocation());
    }
    const focusedListId = goalList.contains(document.activeElement) ? document.activeElement.id : null;
    renderGoals();
    if (focusedListId) document.getElementById(focusedListId)?.focus({ preventScroll: true });
    const page = ticketTarget();
    if (activityTarget()) scrollToActivityRecord();
    else if (page?.kind === "roadmap") ticketReader.scrollToRoadmap(page);
    else if (readingView() || (view === "priorities" && openGoal && needsInlineFocus && !focusedListId)) focusTicket(openGoal, page?.kind === "discussion");
  } catch {
    if (background || !current()) return;
    goalFeedState = "error";
    if (readingView()) renderGoalReading();
    else {
      goalList.setAttribute("aria-busy", "false");
      goalList.innerHTML = '<p class="loading">Goals could not load. <button type="button" class="text-button" data-action="retry-goals">Try again</button></p>';
    }
    renderQueue();
  } finally {
    if (read === boardRead) boardLoading = false;
  }
}

function isBoardView() {
  return view === "priorities" || view === "work" || readingView();
}

function refreshBoard() {
  if (document.hidden || readOnly()) return;
  if (view === "profile" && access.user) profile.show(access, { background: true });
  else if (isBoardView()) loadGoals({ background: true });
}

document.addEventListener("click", async (event) => {
  const row = event.target.closest("[data-open-goal], [data-open-source]");
  if (row && !event.target.closest("button, a, input, select, textarea, label, form, .goal-inline-history")) {
    row.querySelector(".goal-title")?.click();
    return;
  }
  if (!event.defaultPrevented && event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey) {
    const historyLink = event.target.closest('a[href^="#history/"], a[href^="#question/"], a[data-return-from-history]');
    if (historyLink?.hasAttribute("data-return-from-history") && history.state?.arenaHistoryBack) {
      event.preventDefault();
      history.back();
      return;
    }
    if (historyLink && (ticketTarget(historyLink.hash)?.kind === "history" || activityTarget(historyLink.hash)?.kind === "revision")) {
      event.preventDefault();
      openHistoryView(historyLink.hash);
      return;
    }
  }
  const anchor = event.target.closest('a[href^="#goal-"], a[data-back-to-goals], a[data-arena-view]');
  if (anchor && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey) {
    event.preventDefault();
    if (proposal.open) proposal.close();
    const destination = new URL(location.href);
    destination.hash = anchor.hash;
    destination.searchParams.delete("view");
    if (destination.href !== location.href) history.pushState(null, "", destination);
    applyLocation({ pageNavigation: anchor.hasAttribute("data-arena-view") });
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
  if (action === "retry-goals") return loadGoals();
  if (action === "retry-sources") return loadTaskSources(taskSourceOffset, taskSourceBack);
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
      if (view === "profile") {
        history.replaceState(null, "", "#goals");
        applyLocation();
      }
      accessButton.focus();
    } catch (error) {
      announce(error.message);
    }
    return;
  }
  if (action === "propose") return canWrite() && openDraft();
  if (action === "close-proposal") return proposal.close();
  if (action === "ai-roadmap") {
    const goal = goals.find((item) => item.id === id);
    if (goal && inlineEdit?.id === id && editable(goal) && canWrite()) openRoadmapDraft(goal);
    return;
  }
  if (action === "close-ai-roadmap") return aiRoadmapDialog.close();
  if (action === "copy-ai-roadmap-prompt") return copyRoadmapPrompt(button);
  if (action === "evidence-vote") {
    if (mutating || !canWrite()) return;
    mutating = button.disabled = true;
    try {
      const value = button.getAttribute("aria-pressed") === "true" ? 0 : Number(button.dataset.voteValue);
      const feed = await request("api/workers/evidence-vote", {
        goal_id: button.dataset.goal, revision: Number(button.dataset.revision), worker_id: id, value,
      });
      workerReviewVersion++;
      updateGoalWorkers(feed.workers, { events: feed.events, checkpoints: feed.checkpoints, githubAssignmentState });
      document.getElementById(button.id)?.focus({ preventScroll: true });
      announce(value ? "Evidence vote recorded." : "Evidence vote removed.");
    } catch (error) {
      announce(error.message);
    } finally {
      mutating = button.disabled = false;
    }
    return;
  }
  if (action === "show-parent-comment") {
    const parent = document.getElementById(`comment-${id}`);
    if (parent) {
      parent.tabIndex = -1;
      parent.focus({ preventScroll: true });
      parent.scrollIntoView({ block: "nearest" });
    }
    return;
  }
  if (action === "reply-to-comment" || action === "cancel-comment-reply") {
    const goal = goals.find(item => item.id === button.dataset.goal);
    if (!goal || mutating) return;
    if (action === "cancel-comment-reply" || activeReplies.get(goal.id) === id) {
      activeReplies.delete(goal.id);
      if (action === "cancel-comment-reply") replyDrafts.delete(id);
      renderGoals();
      document.getElementById(`comment-${id}`)?.querySelector(".comment-reply")?.focus();
    } else if (canWrite()) {
      if (!replyDrafts.has(id)) replyDrafts.set(id, { id, revision: goal.revision, text: "" });
      activeReplies.set(goal.id, id);
      renderGoals();
      document.getElementById(`comment-${id}`)?.querySelector(".reply-compose textarea")?.focus();
    }
    return;
  }
  if (action === "delete-direction") {
    if (mutating || !canWrite() || !window.confirm("Delete this comment?")) return;
    mutating = button.disabled = true;
    try {
      const board = await request("api/directions/delete", { id });
      goals = board.goals;
      if (activeReplies.get(button.dataset.goal) === id) activeReplies.delete(button.dataset.goal);
      replyDrafts.delete(id);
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
  if (action === "edit-ticket") {
    if (view === "history") return;
    const goal = goals.find((item) => item.id === id);
    if (!goal || (!readOnly() && (!canWrite() || !editable(goal)))) return;
    if (!readingView()) {
      history.pushState(null, "", `#roadmap/${encodeURIComponent(id)}`);
      applyLocation();
    }
    editInPlace(goal);
    return;
  }
  if (action === "edit-proposal") {
    const goal = goals.find(item => item.id === id);
    if (!goal || goalPipelineStatus(goal) !== "proposal" || !canWrite() || !editable(goal)) return;
    inlineHistory = null;
    const { subjects, goal_types: goalTypes } = goalFacets(goal);
    inlineEdit = { ...goal, field: "proposal", goal_type: goalTypes[0], category: subjects[0], initialSubfield: subjects[0] };
    renderGoals();
    goalList.querySelector(".proposal-edit-form textarea")?.focus();
    return;
  }
  if (action === "proposal-history") {
    inlineHistory = id;
    renderGoals();
    document.getElementById(`back-to-proposal-${id}`)?.focus({ preventScroll: true });
    return;
  }
  if (action === "back-to-proposal") {
    const fromHistory = inlineHistory === id;
    inlineHistory = null;
    inlineEdit = null;
    renderGoals();
    document.getElementById(`${fromHistory ? "history" : "edit"}-proposal-${id}`)?.focus({ preventScroll: true });
    return;
  }
  if (action === "cancel-goal-edit") {
    inlineEdit = null;
    renderGoals();
    focusTicketEdit(id);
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
  if (action === "toggle-goal-queue" || action === "submit-goal-review" || action === "return-to-proposal") {
    const goal = goals.find((item) => item.id === id);
    if (!goal || mutating) return;
    const revision = Number(button.dataset.revision);
    if (revision !== goal.revision) {
      renderGoals();
      goalReading.querySelector("[data-ticket-review]")?.focus({ preventScroll: true });
      announce("This ticket changed. Review the latest revision before continuing.");
      return;
    }
    const submitting = action === "submit-goal-review";
    const returning = action === "return-to-proposal";
    const queued = button.dataset.queued === "true";
    const canQueue = queued && goal.approval_required ? goal.can_approve : goal.can_manage_queue;
    const allowed = returning ? goal.can_return_to_proposal : submitting ? goal.can_submit_for_review : canQueue;
    if (!allowed || !canWrite()) return;
    mutating = button.disabled = true;
    try {
      const endpoint = returning ? "return-to-proposal" : submitting ? "submit-for-review" : "queue";
      const board = await request(`api/goals/${endpoint}`, endpoint === "queue" ? { id, queued, revision } : { id, revision });
      goals = board.goals;
      if (returning) {
        history.pushState(null, "", `#goal-${id}`);
        applyLocation();
        announce("Returned to Proposal.");
        return;
      }
      renderGoals();
      const focus = document.getElementById(button.id) ?? goalReading.querySelector(".ticket-results h2");
      focus?.focus({ preventScroll: true });
      announce(submitting ? "Submitted for review." : queued ? (goal.approval_required ? "Revision approved and queued." : "Ticket queued.") : "Ticket paused.");
    } catch (error) {
      announce(error.message);
    } finally {
      mutating = button.disabled = false;
    }
    return;
  }
  if (action === "volunteer-agent") {
    const goal = goals.find((item) => item.id === id);
    if (!goal) return;
    const stage = goalPipelineStatus(goal);
    if (stage === "proposal") {
      if (goal.can_volunteer_draft && !readOnly() && canWrite()) await workerUI.connectDraft(goal);
      return;
    }
    const checkpoints = ticketCheckpoints(goal);
    const requested = button.dataset.checkpoint ? Number(button.dataset.checkpoint) : undefined;
    const step = checkpoints.find(item => item.state === "available" && (requested === undefined || item.checkpoint === requested));
    if (!available(goal) || (checkpoints.length ? !step : stage !== "queued")) return;
    if (!readOnly()) {
      if (canWrite()) await workerUI.connect(goal, step);
      return;
    }
    try {
      const url = revisionBriefURL(goal, step?.checkpoint);
      let text = step ? `Read ${url} for checkpoint ${step.checkpoint} of the saved roadmap.` : promptWithRoadmap(goal);
      if (!step && (isGithubIssue(goal.source_id) || goal.approval_required)) {
        const response = await fetch(url, { method: isGithubIssue(goal.source_id) ? "GET" : "HEAD" });
        if (!response.ok) throw new Error("This ticket is no longer available for dispatch.");
        if (isGithubIssue(goal.source_id)) text = await response.text();
      }
      workerUI.showCopyDialog(`${text}\n\nSaved brief: ${url}`, "Copy this brief into your agent.");
    } catch (error) {
      announce(error.message);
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
    if (event.target.name) inlineEdit[event.target.name] = event.target.value;
    return;
  }
  const form = event.target.closest(".direction-form");
  if (!form) return;
  if (form.dataset.direction) {
    if (editingDirection?.id === form.dataset.direction) editingDirection.text = event.target.value;
    return;
  }
  const text = form.elements.text.value;
  if (form.dataset.replyTo) {
    const draft = replyDrafts.get(form.dataset.replyTo);
    if (draft) draft.text = text;
    return;
  }
  if (text) directionDrafts.set(form.dataset.goal, { text, revision: Number(form.dataset.revision) });
  else {
    directionDrafts.delete(form.dataset.goal);
    const current = goals.find((goal) => goal.id === form.dataset.goal);
    if (current) form.dataset.revision = String(current.revision);
  }
});

function paintAfterBlur() {
  setTimeout(() => {
    if (boardPaintPending) paintBoardUpdate();
    else refreshGoalPipeline();
  }, 0);
}
goalList.addEventListener("focusout", paintAfterBlur);
goalReading.addEventListener("focusout", paintAfterBlur);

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

document.addEventListener("submit", async (event) => {
  const form = event.target;
  if (form === aiRoadmapForm) {
    event.preventDefault();
    const goal = aiRoadmapDraft;
    const roadmap = form.elements.roadmap.value.trim();
    if (!goal || inlineEdit?.id !== goal.id || mutating || !canWrite()) return;
    if (!roadmap) {
      aiRoadmapStatus.textContent = "Paste the generated roadmap.";
      form.elements.roadmap.focus();
      return;
    }
    inlineEdit.roadmap = roadmap;
    inlineEdit.roadmapEditor = startRoadmapEditor(roadmap);
    aiRoadmapDialog.close();
    renderGoals();
    goalReading.querySelector(".goal-edit-form [data-roadmap-start]")?.focus();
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
  const roadmap = form.elements.roadmap;
  if (roadmap && roadmap.value.length > 1_000_000) {
    const input = form.querySelector("[data-roadmap-start]") || roadmap;
    input.setCustomValidity("The roadmap exceeds one million characters.");
    input.reportValidity();
    return;
  }
  if (mutating || !canWrite()) return;
  const submitter = event.submitter;
  const data = Object.fromEntries(new FormData(form));
  let goalId = form.dataset.goal;
  const sourceId = form.dataset.source;
  const directionId = form.dataset.direction;
  const isGoalEdit = form.matches(".goal-edit-form");
  const isProposalEdit = form.matches(".proposal-edit-form");
  if (isGoalEdit && inlineEdit?.id !== goalId) return;
  // Textareas normalize line endings even when untouched. Preserve the original bytes on unrelated edits.
  if (isGoalEdit && roadmap && inlineEdit.roadmap?.replace(/\r\n?/g, "\n") === roadmap.value) {
    data.roadmap = inlineEdit.roadmap;
  }
  if (form === proposalForm) {
    const submit = form.querySelector('[type="submit"]');
    mutating = submit.disabled = true;
    try {
      const board = await request("api/goals", { ...data, evidence: "", queued: false });
      goals = board.goals;
      clearGoalFilters();
      taskSourceFilter.reset();
      proposal.close();
      const url = new URL(location.href);
      url.hash = `#goal-${board.created}`;
      history.pushState(null, "", url);
      applyLocation();
      announce("Proposal posted.");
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
    if (isProposalEdit && data.category === inlineEdit.initialSubfield) delete data.category;
    const board = isProposalEdit
      ? await request("api/goals/edit-proposal", { ...data, id: goalId, revision: inlineEdit.revision })
      : isGoalEdit
      ? await request("api/goals/edit", { title: inlineEdit.title, description: inlineEdit.description, evidence: inlineEdit.evidence,
        ...data, id: goalId, category: inlineEdit.category, revision: inlineEdit.revision,
        ...(inlineEdit.approval_required ? {} : { queued: inlineEdit.queued }) })
      : directionId ? await request("api/directions/edit", { id: directionId, text: data.text })
        : await request("api/directions", { ...data, goal_id: goalId, question_revision: Number(form.dataset.revision),
          ...(form.dataset.replyTo ? { reply_to: form.dataset.replyTo } : {}) });
    if (isGoalEdit) inlineEdit = null;
    else {
      if (directionId) editingDirection = null;
      else if (form.dataset.replyTo) {
        activeReplies.delete(goalId);
        replyDrafts.delete(form.dataset.replyTo);
      } else directionDrafts.delete(goalId);
    }
    goals = board.goals;
    renderGoals();
    if (isGoalEdit) {
      focusTicketEdit(goalId);
    } else {
      document.getElementById("like-" + (directionId ?? board.created))?.focus();
    }
    announce(isGoalEdit ? "Ticket updated." : directionId ? "Comment updated." : "Comment posted.");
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

function requestWorkers(path, payload) {
  if (path !== "api/workers") return request(path, payload);
  // The worker UI reads one snapshot at a time. A newer verdict wins over an outstanding read.
  workerReadVersion = workerReviewVersion;
  const current = goals.find(({ id }) => id === openGoal);
  // The legacy issue detail remains reachable from old direct links only.
  const workerPath = view !== "work" && current && !isFrontierGoal(current) ? "api/workers?scope=legacy" : path;
  return request(workerPath);
}

const globeUI = initGlobe({ request, escape, sampleAvatar });
const sectionLinks = new Map(Array.from(document.querySelectorAll("main.page-editorial-layout"),
  (page) => [page.id, [...page.querySelectorAll(".page-editorial-sidebar a")]]));

function setEditorialSection(links, id) {
  const current = links.find((link) => link.hash === `#${id}`) ?? links[0];
  for (const link of links) {
    if (link === current) link.setAttribute("aria-current", "location");
    else link.removeAttribute("aria-current");
  }
}

const editorialObserver = new IntersectionObserver((entries) => {
  const links = sectionLinks.get(view);
  if (!links) return;
  const top = entries.filter((entry) => entry.isIntersecting && entry.target.closest("main").id === view)
    .sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top)[0];
  if (top) setEditorialSection(links, top.target.parentElement.id);
}, { rootMargin: "-72px 0px -60% 0px" });
for (const links of sectionLinks.values()) {
  for (const link of links) editorialObserver.observe(document.getElementById(link.hash.slice(1)).querySelector("header"));
}

function openFormerDemo() {
  const actual = goals.find((goal) => goal.source_id === "issue-738");
  const url = new URL(location.href);
  openGoal = actual?.id ?? null;
  openSource = null;
  url.hash = actual ? `#goal-${actual.id}` : "#goals";
  history.replaceState(null, "", url);
}

function restorePageScroll(position = [0, 0]) {
  const destination = location.href;
  requestAnimationFrame(() => {
    if (location.href === destination) window.scrollTo(...position);
  });
}

function applyLocation({ focusDiscussion = false, historyPosition, pageNavigation = false } = {}) {
  appliedLocation = location.href;
  const previousView = view;
  const previousGoal = openGoal;
  if (location.hash === "#demo-goal" && goals.length) openFormerDemo();
  const fragment = location.hash;
  const record = activityTarget(fragment);
  const page = ticketTarget(fragment);
  const boardAlreadyStarted = Boolean(workerUI);
  const requested = viewFromLocation();
  openGoal = record?.goal ?? page?.goal ?? (fragment.startsWith("#goal-") ? fragment.slice(6) : null);
  if (requested !== "priorities" || openGoal !== inlineHistory) inlineHistory = null;
  if (inlineEdit?.field === "proposal" && (requested !== "priorities" || openGoal !== inlineEdit.id)) inlineEdit = null;
  if (openGoal) openSource = null;
  if (view !== requested) setView(requested);
  if (requested === "profile") {
    accessReady.then(() => { if (view === "profile") profile.show(access); });
    return;
  }
  if (requested === "work") {
    restorePageScroll(historyPosition ?? undefined);
    return;
  }
  // The profile and agent handoff can advance a ticket ahead of the cached board.
  if (boardAlreadyStarted && !mutating && readingView(requested) && requested !== "history" &&
      (previousView === "profile" || goals.some(goal => goal.id === openGoal && goalPipelineStatus(goal) === "proposal"))) {
    ticketReader.render({ view: requested, goalFeedState: "loading" });
    loadGoals();
    return;
  }
  let rendered;
  if ((requested === "priorities" || readingView()) && (previousView !== requested || previousGoal !== openGoal || record || requested === "history")) {
    rendered = renderGoals();
  }
  const editorialLinks = sectionLinks.get(requested);
  if (editorialLinks) {
    const targetId = fragment === "#arena-workflow" ? "about-design" : fragment.slice(1);
    setEditorialSection(editorialLinks, targetId);
  }
  // Activity and shared roadmap links can name records newer than this tab's board.
  // The initial setView already starts this request on a direct visit.
  if ((record?.kind === "comment" && !document.getElementById(`comment-${record.target}`)) ||
      (openGoal && !goals.some((goal) => goal.id === openGoal))) {
    if (boardAlreadyStarted && goalFeedState !== "loading") loadGoals();
    return;
  }
  if (historyPosition) {
    const returnedLocation = location.href;
    Promise.resolve(rendered).then(() => requestAnimationFrame(() => {
      if (location.href === returnedLocation) window.scrollTo(...historyPosition);
    }));
    return;
  }
  if (pageNavigation || fragment === "#about" || fragment === "#team" || editorialPages.has(fragment.slice(1)) || (fragment === "#goals" && !previousGoal)) restorePageScroll();
  else if (record?.kind === "comment") scrollToActivityRecord();
  else if (page?.kind === "roadmap") ticketReader.scrollToRoadmap(page);
  else if (["ticket", "history"].includes(view) || (requested === "priorities" && openGoal)) focusTicket(openGoal, focusDiscussion || page?.kind === "discussion");
  else if (fragment === "#goals" && previousGoal && previousView === "priorities") focusTicket(previousGoal);
  else if (fragment === "#goals" && readingView(previousView)) {
    (document.getElementById(`title-${previousGoal}`) ?? goalFilters).focus();
  }
  else if (fragment === "#workers" && document.querySelector("#workers")?.hidden) goalList.scrollIntoView();
  else if (fragment) document.getElementById(fragment === "#arena-workflow" ? "about-design" : fragment.slice(1))?.scrollIntoView();
}

const accessReady = request("api/access").then(setAccess).catch(() => {});
const signInReturn = new URL(location.href);
if (signInReturn.searchParams.get("sign-in") === "retry") {
  signInReturn.searchParams.delete("sign-in");
  history.replaceState(history.state, "", signInReturn);
  accessReady.then(() => { if (access.sign_in && !access.user) askForAccess({ retry: true }); });
}
applyLocation();
function onLocationChange(event) {
  if (location.href !== appliedLocation) {
    applyLocation({ historyPosition: event.type === "popstate" ? history.state?.arenaHistoryPosition : null });
  }
}
window.addEventListener("hashchange", onLocationChange);
window.addEventListener("popstate", onLocationChange);
document.addEventListener("visibilitychange", refreshBoard);
setInterval(refreshBoard, 8_000);
