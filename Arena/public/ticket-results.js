import { previewAgentNames, previewWorkerPresentation } from "./preview-roadmaps.js?v=9";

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

const evidenceIcons = {
  file: '<path d="M4 1.5h5L12 4.5v10H4zM9 1.5v3h3M6 8h4m-4 3h4"/>',
  pull: '<circle cx="4" cy="3" r="1.5"/><circle cx="4" cy="13" r="1.5"/><circle cx="12" cy="13" r="1.5"/><path d="M4 4.5v7m8 0V7a3 3 0 0 0-3-3H8m2-2L8 4l2 2"/>',
  commit: '<circle cx="8" cy="8" r="3"/><path d="M1.5 8H5m6 0h3.5"/>',
  url: '<path d="M8 3h5v5m0-5-6 6m4 0v4H3V5h4"/>',
};

export function latestDecision(worker) {
  return worker.reviews?.at(-1)?.decision;
}

export function createTicketResults(root, { escape, sourceURL, githubProfile, formatDate, request, revisionBriefURL, onDecision }) {
  const drafts = new Map();
  const rendered = new WeakMap();

  function reviewForm(goal, worker, previous) {
    const reopen = previous?.decision === "accept";
    return `<form class="result-review-form" data-worker="${escape(worker.id)}" data-goal="${escape(goal.id)}"
      data-revision="${worker.revision}" data-previous="${previous?.id ?? ""}">
      <label>Reason for your decision<textarea name="reason" required maxlength="800" rows="2"></textarea></label>
      <div class="result-review-actions">${reopen
        ? '<button class="button" type="submit" name="decision" value="reopen">Reopen result</button>'
        : `<button class="button button--blue-dark" type="submit" name="decision" value="accept"${worker.summary || worker.evidence_url ? "" : " disabled"}>Accept result</button>
          <button class="button" type="submit" name="decision" value="request-changes">Request changes</button>`}</div>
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
      return `<li><div class="history-entry result-log-byline">
        <strong>${decisions[review.decision]}</strong>${reviewer ? `<span>${reviewer}</span>` : ""}${timeLabel(review.reviewed_at, "result-log-time")}
      </div>${review.reason ? `<p class="result-summary">${escape(review.reason)}</p>` : ""}</li>`;
    }).join("")}</ul>`;
  }

  function submission(goal, worker, readOnly, canReview = false) {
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
      <span class="site-tag contributor-kind${tone ? ` site-tag-${tone}` : ""}">${state}</span>
      ${owner ? `<span class="result-claimant">Claimed by ${owner}</span>` : ""}
      ${timeLabel(worker.updated_at, "contributor-count")}
      <div class="result-artifact-detail">
        <div class="history-entry result-meta">${name ? `<span>Agent ${name}</span>` : ""}${count ? `<span>Agent reported ${count}</span>` : ""}</div>
        ${worker.summary ? `<p class="result-summary">${escape(worker.summary)}</p>` : ""}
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
      ${at ? `<span class="result-log-time">${timePrefix ? `${timePrefix} ` : ""}${timeLabel(at)}</span>` : ""}</div>
      ${count || evidence ? `<div class="history-entry result-meta">${count ? `<span>${count}</span>` : ""}${evidence ? `<a href="${escape(evidence)}" rel="noreferrer">${escape(evidenceLabel(evidence)[0])}</a>` : ""}</div>` : ""}
      ${summary ? `<p class="result-summary">${escape(summary)}</p>` : ""}</li>`;
  }

  function checkpointRows(goal, checkpoints, workers, readOnly) {
    const labels = { blocked: "Waiting for prerequisites", "in-progress": "In progress", "pending-review": "In review", accepted: "Accepted" };
    const current = new Map(workers.map(worker => [worker.id, worker]));
    const id = escape(goal.id);
    return `<ol class="checkpoint-list" aria-label="Roadmap checkpoints">${checkpoints.map(step => {
      const number = step.checkpoint;
      const worker = current.get(step.worker_id);
      const proof = worker?.status === "evidence-ready" ? submission(goal, worker, readOnly,
        !readOnly && worker.can_review) : "";
      return `<li class="checkpoint-row" value="${escape(number)}">
        <div class="checkpoint-heading"><h3>${escape(number)}. <a href="${escape(revisionBriefURL(goal, number))}" target="_blank" rel="noopener">${escape(step.title)}</a></h3>
          ${step.state === "available" ? `<button class="button button--blue-dark" type="button" id="volunteer-${id}-${escape(number)}" data-action="volunteer-agent" data-id="${id}" data-checkpoint="${escape(number)}" aria-label="Volunteer your agent for checkpoint ${escape(number)}">Volunteer your agent</button>` :
            `<span class="site-tag${step.state === "accepted" ? " site-tag-success" : ""}">${labels[step.state] || ""}</span>`}
        </div>
        ${step.state === "blocked" && step.depends_on.length ? `<p class="result-meta">Requires checkpoints ${escape(step.depends_on.join(", "))}.</p>` : ""}
        ${worker?.online ? `<p class="result-meta">Claimed by ${claimant(worker) || agentName(worker)}</p>` : ""}
        ${proof ? `<ul class="contributor-list result-artifacts" aria-label="Checkpoint evidence">${proof}</ul>` : ""}
      </li>`;
    }).join("")}</ol>`;
  }

  function refresh(goal, workers, readOnly, { stage, events = [], feedState = "ready", checkpoints = [] } = {}) {
    const region = root.querySelector("[data-result-submissions]");
    const context = root.querySelector("[data-status-context]");
    if (!region || !context || !goal) return;
    const current = [], log = [];
    const approval = goal.approval?.revision === goal.revision ? goal.approval : null;
    if (approval) {
      log.push({ label: "Approved for dispatch", actor: githubProfile(approval.approver_login), at: approval.approved_at });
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
    const state = { proposal: "Proposal", draft: "Draft", queued: "Queued", "in-progress": "In progress", done: "Complete" }[stage];
    let summary = "";
    if (stage === "draft" && goal.review_submitted_at) summary = "Awaiting maintainer approval.";
    const showState = state && feedState === "ready";
    const approver = approval?.approver_login ? githubProfile(approval.approver_login) : "";
    const contextHtml = showState || approver ? `<div class="history-entry result-context">${showState ? `<span class="filter-chip status-chip">${state}</span>` : ""}${approver ? `<span class="history-entry">Approved by ${approver}</span>` : ""}${summary && showState ? `<span>${summary}</span>` : ""}</div>` : "";
    if (rendered.get(context) !== contextHtml) {
      context.innerHTML = contextHtml;
      rendered.set(context, contextHtml);
    }
    const html = `${feedState !== "ready" ? `<p role="status">${feedState === "loading" ? "Loading reports…" : "Agent reports are unavailable."}</p>` : ""}
      ${feedState === "ready" && checkpoints.length ? checkpointRows(goal, checkpoints, workers, readOnly) : ""}
      ${artifacts.length ? `<ul class="contributor-list result-artifacts" aria-label="Submissions">${artifacts.join("")}</ul>` : ""}
      ${log.length ? `<details class="result-activity"${stage === "in-progress" && !artifacts.length ? " open" : ""}>
        <summary>Activity</summary><ul class="result-log" aria-label="Activity log">${log.map(logRow).join("")}</ul>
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
    for (const form of region.querySelectorAll("form")) {
      const draft = drafts.get(form.dataset.worker);
      if (draft?.previous === form.dataset.previous) form.elements.reason.value = draft.reason;
      if (focusedWorker === form.dataset.worker) form.elements.reason.focus({ preventScroll: true });
    }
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
  return { refresh };
}
