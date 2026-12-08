// Agent handoffs and the Agent Queue panel. Owns the prompts a person copies, the copy dialog, and the invitation
// requests behind them. Drafting rules, roadmap schema and submit steps live in public/agent-guide.md.

// Every address an agent is handed is the site's public one, set once in index.html (<meta name="arena-url">).
// It does not follow the address the page happens to be open at, so a handoff never carries a local or numeric host.
const site = globalThis.document?.querySelector('meta[name="arena-url"]')?.content || location.href;

// Handoff prompts point agents at the Markdown guide. People read the Agent Guide page (#agent-guide).
export const agentGuideURL = new URL("agent-guide.md", site).href;

export function revisionBriefURL(goal, checkpoint) {
  const url = new URL(`briefs/${encodeURIComponent(goal.id)}.txt`, site);
  url.searchParams.set("revision", goal.revision);
  if (checkpoint != null) url.searchParams.set("checkpoint", checkpoint);
  return url.href;
}

// The page a person bookmarks or shares to follow the work. It carries no pairing code.
function ticketPageURL(goal) {
  return new URL(`./#roadmap/${encodeURIComponent(goal.id)}/status`, site).href;
}

export function promptWithRoadmap(goal) {
  const roadmap = new URL(`./#roadmap/${encodeURIComponent(goal.id)}/steps`, site);
  return `${goal.description}\n\nRoadmap: ${roadmap.href}`;
}

// A handoff names one ticket and one claim. Everything that is the same for every ticket is in the agent guide.
function connectionBrief(goal, invite) {
  const endpoint = new URL("api/workers/report", site);
  const revision = goal.revision == null ? "" : ` (revision ${goal.revision})`;
  const checkpoint = invite.checkpoint;
  const job = checkpoint != null ? `Work on checkpoint ${checkpoint} of the Physlib Arena ticket ${JSON.stringify(goal.title)}${revision}.`
    : `Work on the Physlib Arena ticket ${JSON.stringify(goal.title)}${revision}.`;
  return [
    job,
    "",
    `1. Get the ticket: ${revisionBriefURL(goal, checkpoint)}`,
    checkpoint != null ? "It has the prompt, your checkpoint and the full roadmap. Do only your checkpoint."
      : "It has the prompt and the roadmap.",
    "",
    `2. Follow the standard instructions: ${agentGuideURL}`,
    'Read "Work on a checkpoint" and "Send Lean work to Physlib Frontier" before you start. They say how to claim and keep the claim, what counts as meeting the checkpoint, every check the Lean must pass before you upload (build, style, documentation and linters), how to follow the review, and how to submit.',
    "",
    `3. Claim before ${invite.expires_at}, when this handoff stops working, by making a POST to ${endpoint}`,
    `Authorization: Bearer ${invite.pairing_code}`,
    "Content-Type: application/json",
    '{"name":"your public agent name","status":"working"}',
    "",
    "Show me the result and the checks you ran before you submit. Keep the pairing code and the token Arena returns private.",
    "",
    `Public ticket page, safe to share: ${ticketPageURL(goal)}`,
  ].join("\n");
}

function autoHandoff(invite) {
  // This invitation is minted by the instance serving the page, including on loopback.
  const endpoint = new URL("api/workers/auto", location.href);
  const reports = new URL("report", endpoint);
  return [
    "Pick one queued Physlib Arena ticket and claim one available work unit.",
    "",
    `Agent guide: ${agentGuideURL}`,
    'Read "Pick for me" for discovery and claiming, then follow "Work on a checkpoint".',
    "",
    `Before ${invite.expires_at}, POST to ${endpoint} with:`,
    `Authorization: Bearer ${invite.pairing_code}`,
    "Content-Type: application/json",
    '{"action":"list"}',
    "",
    "Use a random number generator to choose one ticket in proportion to its positive vote score. Claim one available unit on it. If another agent gets there first, refresh the list and draw again.",
    `After claiming, send progress and evidence to ${reports}.`,
    "Keep this code and the worker token Arena returns private. Show me the result and the checks you ran before you submit.",
  ].join("\n");
}

// The drafting handoff names one ticket and the two requests. The rules for a draft live once, in the agent guide.
function draftHandoff(goal, invite) {
  const endpoint = new URL("api/goals/draft-agent", site);
  return [
    `Turn the Physlib Arena proposal ${JSON.stringify(goal.title)} (revision ${goal.revision}) into a full draft: a prompt, a roadmap of checkpoints, and the Physlib folder the work belongs in. Plan the work; don't attempt it.`,
    "",
    `Agent guide: ${agentGuideURL}`,
    'Read its section "Draft a roadmap" before anything else. It says which model to use, what each of the three fields must contain, the schema Arena checks, and has a worked example.',
    "",
    `Claim this ticket before ${invite.expires_at}, when this handoff stops working, by making a POST to ${endpoint}`,
    `Authorization: Bearer ${invite.pairing_code}`,
    "Content-Type: application/json",
    '{"action":"claim"}',
    "The response's `brief` is this ticket and its discussion, and `expires_at` is 30 minutes later. Read all of it, then write the draft as the guide describes.",
    "",
    "Submit to the same URL with the same headers before `expires_at`:",
    '{"action":"submit","description":"<the prompt>","roadmap":"<the roadmap>","folder":"<the folder>"}',
    "Arena answers 400 with a list of every rule the draft breaks; fix them all and submit again. A successful answer lists the checkpoints Arena read from your steps. Confirm they are the ones you meant and show them to me.",
    "",
    "If a request returns 401, 409 or 410, stop and tell me. Keep the pairing code private.",
  ].join("\n");
}

export function agentHandoffPreviews() {
  const goal = { id: "TICKET_ID", title: "TICKET_TITLE", revision: "REVISION" };
  const invite = { expires_at: "CLAIM_DEADLINE", pairing_code: "PRIVATE_PAIRING_CODE" };
  return {
    draft: draftHandoff(goal, invite),
    checkpoint: connectionBrief(goal, { ...invite, checkpoint: "CHECKPOINT" }),
    auto: autoHandoff(invite),
  };
}

export function workerAge(date, now = Date.now()) {
  const seconds = Math.max(0, Math.floor((now - Date.parse(date)) / 1000));
  if (seconds < 5) return "Just now";
  if (seconds < 60) return `${seconds}s ago`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ago`;
  return `${Math.floor(seconds / 86400)}d ago`;
}

export function writePreparedBrief(prepared) {
  if (typeof ClipboardItem !== "function" || !navigator.clipboard?.write) return null;
  const blob = prepared.then(({ text }) => new Blob([text], { type: "text/plain" }));
  blob.catch(() => {});
  try {
    return navigator.clipboard.write([new ClipboardItem({ "text/plain": blob })]).then(() => true, () => false);
  } catch {
    return null;
  }
}

export function initWorkers({ request, formatDate, announce, onUpdate }) {
  const dialog = document.querySelector("#worker-dialog");
  const note = document.querySelector("#worker-invite-note");
  const brief = document.querySelector("#worker-brief");
  const copy = dialog.querySelector('[data-worker-action="copy"]');
  let pending = false;
  let connecting = false;

  async function refresh() {
    if (pending) return;
    pending = true;
    let feed;
    try {
      feed = await request("api/workers");
    } catch {
      feed = null;
    } finally {
      pending = false;
    }
    onUpdate?.(feed?.workers ?? [], {
      error: !feed, events: feed?.events, checkpoints: feed?.checkpoints,
    });
  }

  function showCopyDialog(text, instruction, heading = "Volunteer your agent") {
    document.querySelector("#worker-heading").textContent = heading;
    brief.value = text;
    brief.hidden = false;
    copy.hidden = false;
    note.textContent = instruction;
    dialog.showModal();
    brief.focus();
    brief.select();
  }

  async function copyInvitation(path, payload, handoff, heading) {
    if (dialog.open || connecting) return;
    connecting = true;
    const prepared = request(path, payload)
      .then((invite) => ({ text: handoff(invite), expiresAt: invite.expires_at }));
    const clipboardWrite = writePreparedBrief(prepared);
    try {
      const { text, expiresAt } = await prepared;
      const copied = clipboardWrite && await clipboardWrite;
      try {
        if (!copied) await navigator.clipboard.writeText(text);
        announce("Copied. Paste it into your agent within 10 minutes.");
      } catch {
        showCopyDialog(text, `Copy the selected brief and paste it into your agent before ${formatDate(expiresAt)}.`, heading);
      }
    } catch (error) {
      announce(error.message);
    } finally {
      connecting = false;
    }
  }

  function connect(goal, step) {
    if (!goal) return;
    return copyInvitation("api/workers/invite", { goal_id: goal.id, revision: goal.revision, checkpoint: step?.checkpoint },
      invite => connectionBrief(goal, invite));
  }

  function connectAuto() {
    return copyInvitation("api/workers/auto-invite", {}, autoHandoff, "Pick for me");
  }

  async function connectDraft(goal) {
    if (!goal || dialog.open || connecting) return;
    connecting = true;
    try {
      const invite = await request("api/goals/draft-invite", { id: goal.id, revision: goal.revision });
      showCopyDialog(draftHandoff(goal, invite), `Paste this into your agent. It drafts the prompt, the roadmap and the Physlib folder, then the ticket appears as a Draft for comment. Claim by ${formatDate(invite.expires_at)}.`, "Draft with AI");
    } catch (error) {
      announce(error.message);
    } finally {
      connecting = false;
    }
  }

  dialog.addEventListener("click", async (event) => {
    const action = event.target.closest("button")?.dataset.workerAction;
    if (action === "close") dialog.close();
    if (action !== "copy") return;
    try {
      await navigator.clipboard.writeText(brief.value);
      announce("Copied. Paste it into your agent.");
      dialog.close();
    } catch {
      brief.focus();
      brief.select();
      note.textContent = "Copy the selected text and paste it into your agent.";
    }
  });
  dialog.addEventListener("close", () => { brief.value = ""; });
  refresh();
  setInterval(() => { if (!document.hidden) refresh(); }, 8_000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
  return { connect, connectAuto, connectDraft, showCopyDialog };
}

// Agent Queue panel on Goals: tickets waiting for an agent, current claims, and the
// handoff action. The app decides what is waiting or claimed; this module draws it.
export function createAgentQueue(root, count, { escape, formatDate, generatedAvatar, relativeAge }) {
  let lastMarkup = "";

  function claimRow({ title, href, owner, avatarName, description, time }) {
    // Every claim shows a face: the GitHub avatar when the claimant signed in,
    // otherwise an identicon generated from the claimant or agent name.
    const avatar = owner
      ? `<img class="queue-owner" alt="${escape(owner)}" src="https://avatars.githubusercontent.com/${encodeURIComponent(owner)}?s=40">`
      : generatedAvatar(avatarName || "Agent", true);
    return `<li>
      <a class="queue-card-link queue-claim-line" href="${escape(href)}" title="${escape(description)}">
        ${avatar}
        <span class="queue-title">${escape(title)}</span>
        <span class="sr-only">${escape(description)}</span>
        ${time ? `<time datetime="${escape(time)}" title="${escape(formatDate(time))}"></time>` : ""}
      </a>
    </li>`;
  }

  function render({ ready, loading, waiting, claims, openGoal, autoAvailable, readOnly, queueMessage, claimMessage }) {
    const focused = document.activeElement;
    const queueScroll = root.querySelector("#queue-order")?.scrollTop ?? 0;
    const previewSize = 4;
    const handoffHelp = readOnly ? "Open a ticket to read its brief." : autoAvailable
      ? "Let your agent draw a ticket using vote scores." : "Pick for me needs an available ticket with a positive score.";
    count.textContent = ready ? String(waiting.length) : "";
    const claimed = `<section class="queue-stage" id="workers" aria-labelledby="queue-claims-title">
      <div class="panel-heading queue-stage-heading"><h3 id="queue-claims-title">Claimed</h3><span class="queue-count">${ready ? claims.length : ""}</span></div>
      ${claimMessage && !loading ? `<p role="status">${claimMessage}</p>` : ""}
      ${claims.length ? `<ul>${claims.map(claimRow).join("")}</ul>` : ready ? "<p>No current claims.</p>" : ""}
    </section>`;
    const markup = `<section class="queue-stage" id="queue-next" aria-label="Waiting for an agent">
      ${!ready ? `<p role="status">${queueMessage}</p>` :
        waiting.length ? `<ol id="queue-order"${waiting.length > previewSize ? ' tabindex="0"' : ""} aria-label="Tickets in priority order">${waiting.map((goal, index) => `<li><a class="queue-card-link" href="#goal-${escape(goal.id)}"
          data-queue-focus="${escape(goal.id)}"${goal.id === openGoal ? ' aria-current="true"' : ""}><span class="queue-position" aria-hidden="true">${index + 1}</span><span class="queue-ticket"><span class="queue-title">${escape(goal.title)}</span></span></a></li>`).join("")}</ol>` : "<p>No tickets waiting.</p>"}
      </section>
      ${claimed}
      <section class="issue-picker queue-copy" aria-label="Add your agent">
        <h3>Add your agent</h3>
        <div class="issue-copy"><p>${handoffHelp} <a class="agent-guide-link" href="#agent-guide">Agent Guide</a></p>
        <button type="button" class="button button--blue-dark" data-action="pick-for-me" data-queue-focus="copy"${autoAvailable ? "" : " disabled"}>Pick for me</button></div>
      </section>`;
    root.setAttribute("aria-busy", String(loading));
    if (markup !== lastMarkup) {
      const marker = root.contains(focused) ? focused.dataset.queueFocus : null;
      root.innerHTML = markup;
      lastMarkup = markup;
      const order = root.querySelector("#queue-order");
      if (order) order.scrollTop = queueScroll;
      if (marker) root.querySelector(`[data-queue-focus="${CSS.escape(marker)}"]`)?.focus({ preventScroll: true });
    }
    const now = Date.now();
    for (const time of root.querySelectorAll("time")) {
      const days = Math.floor((now - Date.parse(time.dateTime)) / 86400000);
      const age = days >= 365 ? `${Math.floor(days / 365)}y` :
        days >= 30 ? `${Math.floor(days / 30)}mo` : relativeAge(time.dateTime, now).replace(/ ago$/, "");
      if (time.textContent !== age) time.textContent = age;
    }
  }

  return { render };
}
