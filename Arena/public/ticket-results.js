const decisions = {
  accept: "Result accepted",
  "request-changes": "Changes requested",
  reopen: "Result reopened",
};

export function latestDecision(worker) {
  return worker.reviews?.at(-1)?.decision;
}

export function createTicketResults(root, { escape, sourceURL, githubProfile, formatDate, request, onDecision }) {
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

  function artifactTitle(href) {
    const url = new URL(href);
    const path = url.pathname.replace(/\/+$/, "");
    const last = path.split("/").at(-1);
    if (/\.[a-z0-9]{1,12}$/i.test(last)) {
      try { return decodeURIComponent(last); } catch { return last; }
    }
    return url.hostname + path;
  }

  function submission(goal, worker, readOnly, history) {
    const previous = worker.reviews?.at(-1);
    const evidence = sourceURL(worker.evidence_url);
    const decisionsList = (worker.reviews || []).map(review => `<li>
      <strong>${escape(decisions[review.decision])}</strong> · ${githubProfile(review.reviewer_login, { chip: true })}
      <time datetime="${escape(review.reviewed_at)}">${escape(formatDate(review.reviewed_at))}</time>
      <p>${escape(review.reason)}</p></li>`).join("");
    const current = goal.revision === worker.revision && goal.queued;
    const canReview = !readOnly && !history && worker.can_review && current && goal.approval?.revision === worker.revision;
    const byline = [
      escape(worker.name),
      worker.owner_github ? githubProfile(worker.owner_github, { chip: true }) : "",
      worker.updated_at ? `<time datetime="${escape(worker.updated_at)}">${escape(formatDate(worker.updated_at))}</time>` : "",
      history ? `<a href="#question/${encodeURIComponent(goal.id)}/revision/${worker.revision}">Ticket version ${worker.revision}</a>` : "",
      current && !previous ? "Awaiting review" : "",
    ].filter(Boolean).join(" · ");
    return `<section class="result-submission">
      ${evidence ? `<h3><a href="${escape(evidence)}" rel="noreferrer">${escape(artifactTitle(evidence))}</a></h3>` : ""}
      ${worker.summary && !evidence ? `<p class="result-summary">${escape(worker.summary)}</p>` : ""}
      <p class="result-byline">${byline}</p>
      ${worker.summary && evidence ? `<p class="result-summary">${escape(worker.summary)}</p>` : ""}
      ${decisionsList ? `<ol class="result-decisions">${decisionsList}</ol>` : ""}
      ${canReview ? reviewForm(goal, worker, previous) : ""}
    </section>`;
  }

  function refresh(goal, workers, readOnly) {
    const region = root.querySelector("[data-result-submissions]");
    if (!region || !goal) return;
    const history = region.dataset.resultSubmissions === "history";
    const submissions = workers.filter(worker => {
      if (worker.status !== "evidence-ready" || worker.revision == null) return false;
      if (history) return true;
      const decision = latestDecision(worker);
      return goal.queued && worker.revision === goal.revision && (!decision || decision === "accept");
    });
    const html = submissions.length ? `<h2 id="results-${escape(goal.id)}" tabindex="-1">${history ? "Submission history" : "Submitted work"}</h2>
      ${submissions.map(worker => submission(goal, worker, readOnly, history)).join("")}` : "";
    if (rendered.get(region) === html) return;
    const focused = document.activeElement;
    const focusedWorker = focused?.matches(".result-review-form textarea") && focused.form.dataset.worker;
    region.hidden = !html;
    region.innerHTML = html;
    rendered.set(region, html);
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
      onDecision(response.workers);
      root.querySelector("[data-result-submissions] h2")?.focus({ preventScroll: true });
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
