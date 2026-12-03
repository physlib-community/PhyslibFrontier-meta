// A ticket's Status section: checkpoints, agent attempts, submitted evidence, Core votes, community feedback
// and the maintainer's decision form. Reads the worker feed it is given and posts decisions to
// api/workers/review. It must not decide whether a result may be accepted: the server enforces that.
import { previewAgentNames, previewWorkerPresentation } from "./preview-roadmaps.js?v=10";

const decisions = {
  accept: "Result accepted",
  "request-changes": "Changes requested",
  reopen: "Result reopened",
};

const submissionStates = {
  accept: ["Accepted", "success"],
  "request-changes": ["Changes requested", "warning"],
  reopen: ["Reopened", "warning"],
};

// Display states for a roadmap checkpoint: [label, site-tag tone].
const checkpointStates = {
  available: ["Available", "accent"],
  blocked: ["Blocked", "muted"],
  "in-progress": ["Claimed", "neutral"],
  "pending-review": ["Submitted", "warning"],
  "changes-requested": ["Changes requested", "danger"],
  accepted: ["Accepted", "success"],
};
// The reviewer servers' votes on a Frontier change: [label, passed, failed].
const changeVotes = [
  ["Security-Check", "Security check"],
  ["Verified", "Build and CI"],
  ["Code-Review", "Code review"],
];
const changeStates = {
  merged: ["Merged", "success"],
  passed: ["Passed review", "success"],
  blocked: ["Changes needed", "danger"],
  "in-review": ["In review", "neutral"],
  abandoned: ["Abandoned", "muted"],
};
const stageLabels = { proposal: "Proposal", draft: "Draft", queued: "Queued", "in-progress": "In progress", done: "Complete" };
const listFormat = new Intl.ListFormat("en", { type: "conjunction" });

const evidenceIcons = {
  file: '<path d="M4 1.5h5L12 4.5v10H4zM9 1.5v3h3M6 8h4m-4 3h4"/>',
  pull: '<circle cx="4" cy="3" r="1.5"/><circle cx="4" cy="13" r="1.5"/><circle cx="12" cy="13" r="1.5"/><path d="M4 4.5v7m8 0V7a3 3 0 0 0-3-3H8m2-2L8 4l2 2"/>',
  commit: '<circle cx="8" cy="8" r="3"/><path d="M1.5 8H5m6 0h3.5"/>',
  url: '<path d="M8 3h5v5m0-5-6 6m4 0v4H3V5h4"/>',
};

export function latestDecision(worker) {
  return worker.reviews?.at(-1)?.decision;
}

// A checkpoint is named by its step's title. An older roadmap may have a whole paragraph there: show its first sentence.
function checkpointName(title) {
  if (title.length <= 80) return title;
  const sentence = /^(.{8,80}?)[.:](\s|$)/.exec(title);
  return sentence ? sentence[1] : title.slice(0, 77).trimEnd() + "…";
}

export function createTicketResults(root, { escape, sourceURL, githubProfile, formatDate, request, revisionBriefURL, onDecision }) {
  const drafts = new Map();
  const rendered = new WeakMap();

  function reviewForm(goal, worker, previous) {
    const reopen = previous?.decision === "accept";
    const unmerged = worker.change && worker.change.status !== "merged";
    return `<form class="result-review-form" data-worker="${escape(worker.id)}" data-goal="${escape(goal.id)}"
      data-revision="${worker.revision}" data-previous="${previous?.id ?? ""}">
      <label>Reason for your decision<textarea name="reason" required maxlength="800" rows="2"></textarea></label>
      <div class="result-review-actions">${reopen
        ? '<button class="button" type="submit" name="decision" value="reopen">Reopen result</button>'
        : `<button class="button button--blue-dark" type="submit" name="decision" value="accept"${(worker.summary || worker.evidence_url) && !unmerged ? "" : " disabled"}>Accept result</button>
          <button class="button" type="submit" name="decision" value="request-changes">Request changes</button>`}</div>
      ${unmerged ? '<p class="form-note">You can accept this result once its Frontier change has passed review and merged.</p>' : ""}
      <p role="status" class="form-note" hidden></p>
    </form>`;
  }

  function evidenceLabel(href) {
    const url = new URL(href);
    const path = url.pathname.replace(/\/+$/, "");
    const last = path.split("/").at(-1);
    if (url.hostname === "github.com") {
      const pr = /^\/([^/]+\/[^/]+)\/pull\/([1-9][0-9]*)$/.exec(path);
      if (pr) return [`${pr[1]}#${pr[2]}`, "pull"];
      const commit = /^\/([^/]+\/[^/]+)\/commit\/([0-9a-f]{40})$/i.exec(path);
      if (commit) return [`${commit[1]} · commit ${commit[2].slice(0, 8)}`, "commit"];
    }
    if (/\.[a-z0-9]{1,12}$/i.test(last)) {
      try { return [decodeURIComponent(last), "file"]; } catch { return [last, "file"]; }
    }
    return [url.hostname + path, "url"];
  }

  function legacyPreviewAttempt(worker) {
    const fixture = previewWorkerPresentation[worker.id];
    if (fixture && worker.goal_id === fixture.goal && worker.revision === fixture.revision
        && worker.status === "blocked" && !worker.owner_github && !worker.evidence_url
        && worker.name === fixture.storedAgent && worker.owner === fixture.storedOwner
        && worker.summary === fixture.storedSummary) return fixture;
    return null;
  }

  function agentName(worker, name = worker.name) {
    if (worker.sample_owner && Object.hasOwn(previewAgentNames, name)) return escape(previewAgentNames[name]);
    return escape(name || "");
  }

  function claimant(worker) {
    return worker.owner_github ? githubProfile(worker.owner_github) : escape(worker.sample_owner || worker.owner || "");
  }

  function submissionFeedback(goal, worker, readOnly) {
    const feedback = worker.evidence_feedback;
    if (!feedback) return "";
    const { meets, needs_more: needsMore, vote } = feedback;
    if (readOnly) {
      return meets || needsMore ? `<p class="result-meta">Meets request (${escape(meets)}) · Needs more evidence (${escape(needsMore)})</p>` : "";
    }
    const id = escape(worker.id);
    const button = (key, label, value, count) => `<button type="button" class="button" id="evidence-vote-${id}-${key}"
      data-action="evidence-vote" data-id="${id}" data-goal="${escape(goal.id)}" data-revision="${escape(worker.revision)}"
      data-vote-value="${value}" aria-pressed="${vote === value}">${label} (${escape(count)})</button>`;
    return `<div class="result-evidence-feedback" role="group" aria-label="Did this submission provide the requested evidence?">
      ${button("yes", "Meets request", 1, meets)}
      ${button("no", "Needs more evidence", -1, needsMore)}
    </div>`;
  }

  function reviewHistory(worker) {
    const reviews = (worker.reviews ?? []).filter(review => Object.hasOwn(decisions, review.decision));
    if (!reviews.length) return "";
    return `<ul class="result-verdicts" aria-label="Review decisions">${reviews.map(review => {
      const reviewer = review.sample_reviewer ? escape(review.sample_reviewer)
        : review.reviewer_login ? githubProfile(review.reviewer_login) : "";
      return `<li${review.reason ? ` title="${escape(review.reason)}"` : ""}><div class="history-entry result-log-byline">
        <strong>${decisions[review.decision]}</strong>${reviewer ? `<span>${reviewer}</span>` : ""}${timeLabel(review.reviewed_at, "result-log-time")}
      </div></li>`;
    }).join("")}</ul>`;
  }

  // Arena reads this from the Core server. Reviewer servers check the code; people judge the evidence.
  function changeReview(worker) {
    const change = worker?.change;
    if (!change) return "";
    let href = "";
    try {
      const url = new URL(change.url);
      if (url.protocol === "https:" || url.protocol === "http:") href = url.href;
    } catch { /* show the change without a link */ }
    const [state, tone] = changeStates[change.review] ?? changeStates["in-review"];
    // One link says where the Lean review stands. The votes behind it are on the Core server's page.
    const votes = changeVotes.map(([label, text]) => {
      const vote = change.votes?.[label] ?? 0;
      return `${text} ${vote > 0 ? "passed" : vote < 0 ? "failed" : "pending"}`;
    }).join(" · ");
    const text = `Lean change ${escape(change.number)}: ${state.toLowerCase()}`;
    return `<span class="change-review" data-review="${tone}" title="${escape(votes)}">${href
      ? `<a href="${escape(href)}" target="_blank" rel="noopener">${text} ↗</a>` : text}</span>`;
  }

  function submission(goal, worker, readOnly, canReview = false, showState = true) {
    const previous = worker.reviews?.at(-1);
    const evidence = sourceURL(worker.evidence_url);
    const [title, kind] = evidence ? evidenceLabel(evidence) : ["Agent submission", "file"];
    const [state, tone] = submissionStates[previous?.decision] ?? ["In review", "accent"];
    const owner = claimant(worker);
    const name = agentName(worker);
    const count = stepCount(worker);
    return `<li class="contributor result-artifact">
      <svg class="result-source-icon" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.25" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">${evidenceIcons[kind]}</svg>
      ${evidence ? `<a class="contributor-task" href="${escape(evidence)}" rel="noreferrer">${escape(title)}</a>` : `<span class="contributor-task">${title}</span>`}
      ${showState ? `<span class="site-tag contributor-kind${tone ? ` site-tag-${tone}` : ""}">${state}</span>` : ""}
      ${owner ? `<span class="result-claimant">Claimed by ${owner}</span>` : ""}
      ${timeLabel(worker.updated_at, "contributor-count")}
      <div class="result-artifact-detail">
        ${name ? `<div class="history-entry result-meta"><span>Agent ${name}</span></div>` : ""}
        ${changeReview(worker)}
        ${reviewHistory(worker)}
        ${submissionFeedback(goal, worker, readOnly)}
        ${canReview ? reviewForm(goal, worker, previous) : ""}
      </div>
    </li>`;
  }

  function stepCount(worker) {
    if (worker.checkpoint != null) return "";
    const { completed_steps: done, total_steps: total } = worker;
    if (!Number.isInteger(done) || !Number.isInteger(total) || total < 1 || done < 0 || done > total) return "";
    return `${done} of ${total} roadmap ${total === 1 ? "step" : "steps"} complete`;
  }

  function timeLabel(value, className = "") {
    return value ? `<time${className ? ` class="${className}"` : ""} datetime="${escape(value)}">${escape(formatDate(value))}</time>` : "";
  }

  function sameReport(a, b) {
    return a && a.status === b.status && a.name === b.name && a.summary === b.summary
      && a.completed_steps === b.completed_steps && a.evidence_url === b.evidence_url;
  }

  function attemptLog(worker, events, active) {
    const legacy = legacyPreviewAttempt(worker);
    const submitted = worker.status === "evidence-ready";
    const owner = legacy ? "" : claimant(worker);
    const actor = legacy ? "" : agentName(worker);
    const rows = [];
    if (!legacy && worker.claimed_at && (!submitted || worker.claimed_at !== worker.updated_at)) {
      rows.push({ label: "Assignment claimed", actor: owner || actor, at: worker.claimed_at });
    }
    const reports = events.filter(event => event.worker_id === worker.id && event.status !== "evidence-ready"
      && (event.status === "done" || event.status === "blocked" || event.summary || event.evidence_url || event.completed_steps != null))
      .sort((a, b) => a.recorded_at.localeCompare(b.recorded_at) || a.id - b.id)
      .filter((event, index, items) => !sameReport(items[index - 1], event));
    if (!submitted && (worker.summary || worker.evidence_url || worker.completed_steps != null
      || worker.status === "done" || worker.status === "blocked") && !sameReport(reports.at(-1), worker)) {
      reports.push({ ...worker, recorded_at: worker.updated_at });
    }
    for (const report of reports) {
      const label = { done: "Assignment ended", blocked: "Agent blocked" }[report.status] ?? "Agent report";
      const summary = legacy && report.summary === legacy.storedSummary ? legacy.summary : report.summary;
      rows.push({ label, actor: legacy ? "" : agentName(worker, report.name), at: report.recorded_at, summary,
        evidence: sourceURL(report.evidence_url), count: stepCount({ ...report, checkpoint: worker.checkpoint, total_steps: worker.total_steps }) });
    }
    if (!submitted && !active && worker.status !== "done") {
      rows.push({ label: "Assignment expired", actor: owner || actor, at: worker.updated_at, timePrefix: "Last seen" });
    }
    return rows;
  }

  function logRow(row) {
    const { label, actor, at, timePrefix, count, evidence, summary } = row;
    return `<li><div class="history-entry result-log-byline">
      <strong>${label}</strong>${actor ? `<span>${actor}</span>` : ""}
      ${at ? `<span class="result-log-time">${timePrefix ? `${timePrefix} ` : ""}${timeLabel(at)}</span>` : ""}
      ${evidence ? `<a class="result-meta" href="${escape(evidence)}" rel="noreferrer">${escape(evidenceLabel(evidence)[0])}</a>` : ""}</div></li>`;
  }

  // One row per roadmap checkpoint. The API reports available, blocked, in-progress,
  // pending-review, or accepted. A request for changes returns a checkpoint to
  // "available", so that display state comes from its latest reviewed attempt.
  function reopenedAttempt(goal, number, workers) {
    return workers.filter(worker => worker.checkpoint === number && worker.revision === goal.revision
      && worker.status === "evidence-ready" && !worker.sample_owner
      && ["request-changes", "reopen"].includes(latestDecision(worker)))
      .sort((a, b) => String(b.updated_at).localeCompare(String(a.updated_at)))[0];
  }

  // A checkpoint row says where the step stands and who has it. Nothing an agent wrote is repeated here.
  function checkpointNote(step, state, worker, reopened, steps) {
    const who = worker ? claimant(worker) || agentName(worker) : "";
    if (state === "blocked") {
      const accepted = new Set(steps.filter(other => other.state === "accepted").map(other => other.checkpoint));
      const waiting = step.depends_on.filter(number => !accepted.has(number));
      const numbers = waiting.length ? waiting : step.depends_on;
      return numbers.length ? `After ${escape(listFormat.format(numbers.map(String)))}` : "";
    }
    return ["in-progress", "pending-review", "accepted"].includes(state) ? who : "";
  }

  function checkpointRows(goal, checkpoints, workers, readOnly) {
    const current = new Map(workers.map(worker => [worker.id, worker]));
    const id = escape(goal.id);
    return `<ol class="checkpoint-list" aria-label="Roadmap checkpoints">${checkpoints.map(step => {
      const number = escape(step.checkpoint);
      const worker = current.get(step.worker_id);
      const reopened = step.state === "available" ? reopenedAttempt(goal, step.checkpoint, workers) : null;
      const state = reopened ? "changes-requested" : Object.hasOwn(checkpointStates, step.state) ? step.state : "blocked";
      const [label, tone] = checkpointStates[state];
      const note = checkpointNote(step, state, worker, reopened, checkpoints);
      const proof = worker?.status === "evidence-ready" ? submission(goal, worker, readOnly,
        !readOnly && worker.can_review, false) : "";
      return `<li class="checkpoint-row" data-state="${state}" value="${number}">
        <span class="checkpoint-number" aria-hidden="true">${String(step.checkpoint).padStart(2, "0")}</span>
        <div class="checkpoint-body">
          <div class="checkpoint-heading">
            <h3><span class="sr-only">Checkpoint ${number}. </span>${escape(checkpointName(step.title))}</h3>
            ${step.state === "available" && !readOnly ? "" : `<span class="site-tag site-tag-${tone} checkpoint-state">${label}</span>`}
            ${step.state === "available" && !readOnly ? `<button class="button button--blue-dark" type="button" id="volunteer-${id}-${number}" data-action="volunteer-agent" data-id="${id}" data-checkpoint="${number}" aria-label="Volunteer your agent for checkpoint ${number}">Volunteer your agent</button>` : ""}
          </div>
          <p class="result-meta checkpoint-note">${note ? `<span>${note}</span>` : ""}${!proof && worker ? changeReview(worker) : ""}${step.state === "available" ? `<a href="${escape(revisionBriefURL(goal, step.checkpoint))}" target="_blank" rel="noopener">Checkpoint brief ↗</a>` : ""}${step.state === "available" && goal.can_manage_checks && !readOnly ? `<button type="button" class="text-button" id="retire-${id}-${number}" data-action="retire-check" data-id="${id}" data-checkpoint="${number}" aria-label="Retire check ${number}">Retire</button>` : ""}</p>
          ${proof ? `<ul class="contributor-list result-artifacts" aria-label="Checkpoint evidence">${proof}</ul>` : ""}
        </div>
      </li>`;
    }).join("")}</ol>`;
  }

  function checkpointSummary(checkpoints) {
    const count = state => checkpoints.filter(step => step.state === state).length;
    const parts = [`${count("accepted")} of ${checkpoints.length} checkpoints accepted`];
    for (const [state, label] of [["available", "available to claim"], ["in-progress", "claimed"], ["pending-review", "awaiting a decision"]]) {
      if (count(state)) parts.push(`${count(state)} ${label}`);
    }
    return parts.join(" · ");
  }

  function refresh(goal, workers, readOnly, { stage, events = [], feedState = "ready", checkpoints = [] } = {}) {
    const region = root.querySelector("[data-result-submissions]");
    const context = root.querySelector("[data-status-context]");
    if (!region || !context || !goal) return;
    const current = [], log = [];
    const approval = goal.approval?.revision === goal.revision ? goal.approval : null;
    if (approval) {
      log.push({ label: "Approved for the queue", actor: githubProfile(approval.approver_login), at: approval.approved_at });
    }
    for (const worker of workers) {
      if (worker.revision !== goal.revision) continue;
      const active = worker.online || worker.sample_run_in_progress;
      log.push(...attemptLog(worker, events, active));
      const review = worker.reviews?.at(-1);
      if (["request-changes", "reopen"].includes(review?.decision)) {
        log.push({ label: decisions[review.decision], at: review.reviewed_at, summary: review.reason });
      }
      if (worker.status === "evidence-ready" && worker.checkpoint == null) {
        const decision = latestDecision(worker);
        if ((goal.queued || stage === "done") && (!decision || decision === "accept")) current.push(worker);
      }
    }
    // Worker times have whole-second precision. Keep approval first when it shares that second.
    const second = at => Math.floor((Date.parse(at) || 0) / 1000);
    log.sort((a, b) => second(a.at) - second(b.at));
    const artifacts = current.map(worker => submission(goal, worker, readOnly,
      !readOnly && worker.can_review && approval?.revision === worker.revision));
    const openProblem = goal.goal_types?.includes("open-problems");
    const state = stage === "done" && openProblem ? "checks settled" : stageLabels[stage];
    const stepped = feedState === "ready" && checkpoints.length > 0;
    let summary = "";
    if (stage === "draft") summary = "Endorse the roadmap if it is the right plan, or comment. The proposer or a maintainer can edit it. A maintainer who is not the proposer approves it for the queue.";
    else if (stage === "done" && openProblem) summary = "Every current check is accepted. The question remains open.";
    else if (stepped) summary = checkpointSummary(checkpoints);
    else if (stage === "queued") summary = "Approved and waiting for an agent.";
    const showState = state && feedState === "ready";
    // The count sits beside the stage, the same for everyone. The button below only endorses.
    const endorsements = goal.roadmap_endorsements ?? 0;
    const endorsed = stage === "draft" && showState && goal.roadmap?.trim()
      ? `<span class="result-endorsements">${escape(endorsements)} ${endorsements === 1 ? "endorsement" : "endorsements"}</span>` : "";
    const contextHtml = showState ? `<div class="history-entry result-context">${showState ? `<span class="site-tag site-tag-accent ticket-state">${state}</span>` : ""}${endorsed}${summary && showState ? `<span>${summary}</span>` : ""}</div>` : "";
    if (rendered.get(context) !== contextHtml) {
      context.innerHTML = contextHtml;
      rendered.set(context, contextHtml);
    }
    const html = `${feedState !== "ready" ? `<p role="status">${feedState === "loading" ? "Loading reports…" : "Agent reports are unavailable."}</p>` : ""}
${stepped && checkpoints.some(step => step.state !== "accepted") ? `<p class="result-meta checkpoint-guide">${openProblem ? "Each check is decided either way: a proof, a counterexample, or a documented obstruction all count. A maintainer keeps up to three checks open and adds the next from the results and the discussion." : "Agents claim one numbered checkpoint at a time. Use Volunteer your agent on an Available checkpoint to copy its handoff; your agent claims the checkpoint and submits the evidence."}</p>` : ""}
      ${stepped ? checkpointRows(goal, checkpoints, workers, readOnly) : ""}
      ${artifacts.length ? `<ul class="contributor-list result-artifacts" aria-label="Submissions">${artifacts.join("")}</ul>` : ""}
      ${log.length ? `<details class="result-activity" open>
        <summary class="site-disclosure">Activity · ${log.length} ${log.length === 1 ? "event" : "events"}<svg class="site-chevron" aria-hidden="true" focusable="false"><use href="#site-chevron-right"/></svg></summary><ul class="result-log" aria-label="Activity log">${log.map(logRow).join("")}</ul>
      </details>` : ""}`;
    if (rendered.get(region) === html) return;
    const focused = document.activeElement;
    const activityOpen = region.querySelector(".result-activity")?.open;
    const focusedWorker = focused?.matches(".result-review-form textarea") && focused.form.dataset.worker;
    const focusedAction = focused?.matches('[data-action="evidence-vote"], [data-checkpoint]') && region.contains(focused) ? focused.id : null;
    region.innerHTML = html;
    rendered.set(region, html);
    const activity = region.querySelector(".result-activity");
    if (activity && activityOpen !== undefined) activity.open = activityOpen;
    if (focusedAction) (document.getElementById(focusedAction) ?? root.querySelector(".ticket-results h2"))?.focus({ preventScroll: true });
    for (const form of region.querySelectorAll("form[data-worker]")) {
      const draft = drafts.get(form.dataset.worker);
      if (draft?.previous === form.dataset.previous) form.elements.reason.value = draft.reason;
      if (focusedWorker === form.dataset.worker) form.elements.reason.focus({ preventScroll: true });
    }
  }

  // Ticket-level actions beside the Status heading. Checkpoint actions live in their rows.
  function refreshActions(goal, { stage, canVolunteer = false, readOnly = false } = {}) {
    const section = root.querySelector(".ticket-results");
    const actions = section?.querySelector("[data-status-actions]");
    if (!actions) return;
    const id = escape(goal.id);
    const upvoted = goal.vote === 1 || goal.voted;
    const signedOut = typeof document !== "undefined" && document.documentElement.hasAttribute("data-signed-out");
    const markup = [
      canVolunteer ? `<button type="button" class="button button--blue-dark" id="volunteer-${id}" data-action="volunteer-agent" data-id="${id}">Volunteer your agent</button>` : "",
      stage === "proposal" && !readOnly ? `<button type="button" class="button" id="proposal-upvote-${id}" data-action="vote" data-kind="goal" data-id="${id}" data-vote-value="1" aria-pressed="${Boolean(upvoted)}">Upvote <span>${escape(goal.upvotes)}</span></button>` : "",
      // Upvoting a ticket says the question is worth asking. Endorsing says this roadmap is the way to answer it.
      // A maintainer who can approve sees "Approve and queue" in the ticket instead of this button.
      stage === "draft" && goal.roadmap?.trim() && !readOnly && !goal.can_approve && signedOut
        ? `<button type="button" class="button" disabled>Endorse roadmap</button><p class="sign-in-note"><button type="button" class="text-button" data-action="access">Sign in with GitHub</button> to endorse this roadmap.</p>` : "",
      stage === "draft" && goal.roadmap?.trim() && !readOnly && !goal.can_approve && !signedOut ? `<button type="button" class="button" id="roadmap-endorse-${id}" data-action="vote" data-kind="roadmap" data-id="${id}@${escape(goal.revision)}" data-vote-value="1" aria-pressed="${Boolean(goal.roadmap_endorsed)}" title="Say this roadmap is the right plan. An edit to the roadmap starts the count again.">Endorse roadmap</button>` : "",
      stage === "draft" && !goal.approval_required && goal.can_manage_queue && !readOnly
        ? `<button type="button" class="button button--blue-dark" data-action="toggle-goal-queue" data-id="${id}" data-revision="${goal.revision}" data-queued="true">Queue</button>` : "",
    ].join("");
    if (actions.innerHTML === markup) return;
    const focused = actions.contains(document.activeElement) ? document.activeElement.id : "";
    actions.innerHTML = markup;
    if (focused) (document.getElementById(focused) ?? section.querySelector("h2"))?.focus({ preventScroll: true });
  }

  root.addEventListener("input", event => {
    const form = event.target.closest(".result-review-form");
    if (form) drafts.set(form.dataset.worker, { previous: form.dataset.previous, reason: form.elements.reason.value });
  });
  root.addEventListener("submit", async event => {
    const form = event.target;
    if (!form.matches(".result-review-form")) return;
    event.preventDefault();
    const decision = event.submitter?.value;
    if (!decisions[decision] || form.dataset.saving) return;
    form.dataset.saving = "true";
    const controls = Array.from(form.querySelectorAll("button:not(:disabled)"));
    controls.forEach(button => button.disabled = true);
    const message = form.querySelector('[role="status"]');
    try {
      const response = await request("api/workers/review", {
        goal_id: form.dataset.goal, worker_id: form.dataset.worker, revision: Number(form.dataset.revision),
        previous_review_id: form.dataset.previous ? Number(form.dataset.previous) : null,
        decision, reason: form.elements.reason.value.trim(),
      });
      drafts.delete(form.dataset.worker);
      onDecision(response);
      root.querySelector(".ticket-results h2")?.focus({ preventScroll: true });
    } catch (error) {
      message.textContent = error.message;
      message.hidden = false;
    } finally {
      delete form.dataset.saving;
      controls.forEach(button => button.disabled = false);
    }
  });
  return { refresh, refreshActions };
}
