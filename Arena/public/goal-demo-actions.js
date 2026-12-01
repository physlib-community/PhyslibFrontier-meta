export const demoActionsMarkup = `
  <section class="panel goal-demo-panel" aria-labelledby="goal-demo-vote-heading">
    <h3 id="goal-demo-vote-heading">Vote on this goal</h3>
    <p>Votes help rank ready work in the Arena. Try a vote in this demo.</p>
    <div class="goal-demo-action-row">
      <button class="button" id="goal-demo-vote" type="button" aria-pressed="false">Upvote this goal</button>
      <p class="goal-demo-feedback" id="goal-demo-vote-status" role="status"></p>
    </div>
  </section>
  <section class="panel goal-demo-panel" aria-labelledby="goal-demo-agent-heading">
    <h3 id="goal-demo-agent-heading">Run my agent</h3>
    <p id="goal-demo-agent-description">Volunteer your own agent quota for this goal. Your demo choice stays in this tab.</p>
    <div class="goal-demo-action-row">
      <button class="button" id="goal-demo-agent" type="button" aria-pressed="false"
        aria-describedby="goal-demo-agent-description">Opt in to use my agent</button>
      <p class="goal-demo-feedback" id="goal-demo-agent-status" role="status"></p>
    </div>
  </section>
  <section class="panel goal-demo-panel" aria-labelledby="goal-demo-result-heading">
    <h3 id="goal-demo-result-heading">Draft results for Frontier X</h3>
    <p>Record a rough result or supporting material for review in this tab.</p>
    <form class="goal-demo-form" id="goal-demo-result-form" novalidate>
      <label for="goal-demo-result-text">Rough result</label>
      <textarea id="goal-demo-result-text" rows="4"></textarea>
      <div class="goal-demo-field-grid">
        <div>
          <label for="goal-demo-repository">HTTPS repository URL</label>
          <input id="goal-demo-repository" type="url" spellcheck="false">
        </div>
        <div>
          <label for="goal-demo-commit">Commit (optional)</label>
          <input id="goal-demo-commit" type="text" spellcheck="false">
        </div>
        <div>
          <label for="goal-demo-lean-file">Lean file</label>
          <input id="goal-demo-lean-file" type="file" accept=".lean">
        </div>
        <div>
          <label for="goal-demo-patch-file">Patch</label>
          <input id="goal-demo-patch-file" type="file" accept=".patch,.diff">
        </div>
      </div>
      <div class="goal-demo-action-row">
        <button class="button primary" type="submit">Record draft</button>
        <p class="goal-demo-feedback" id="goal-demo-result-status" role="status"></p>
      </div>
    </form>
    <section class="goal-demo-receipt" id="goal-demo-result-receipt" aria-labelledby="goal-demo-receipt-heading" hidden>
      <h4 id="goal-demo-receipt-heading" tabindex="-1">Frontier X demo receipt</h4>
      <dl class="goal-demo-receipt-fields"></dl>
    </section>
  </section>`;

function bindToggle(root, control, onMessage, offMessage) {
  const button = root.querySelector(`#goal-demo-${control}`);
  const status = root.querySelector(`#goal-demo-${control}-status`);
  button.onclick = () => {
    const pressed = button.getAttribute("aria-pressed") !== "true";
    button.setAttribute("aria-pressed", String(pressed));
    status.textContent = pressed ? onMessage : offMessage;
  };
}

function isHTTPSRepository(value) {
  try {
    const url = new URL(value);
    return url.protocol === "https:" && Boolean(url.hostname) && !url.username && !url.password;
  } catch {
    return false;
  }
}

export function initDemoActions(root) {
  const form = root.querySelector("#goal-demo-result-form");
  if (!form) return;

  bindToggle(root, "vote", "Demo upvote recorded.", "Demo upvote removed.");
  bindToggle(root, "agent", "Demo agent opt-in recorded.", "Demo agent opt-in removed.");

  const roughResult = form.querySelector("#goal-demo-result-text");
  const repository = form.querySelector("#goal-demo-repository");
  const commit = form.querySelector("#goal-demo-commit");
  const leanFile = form.querySelector("#goal-demo-lean-file");
  const patchFile = form.querySelector("#goal-demo-patch-file");
  const status = form.querySelector("#goal-demo-result-status");
  const receipt = root.querySelector("#goal-demo-result-receipt");
  const fields = receipt.querySelector("dl");

  form.onsubmit = (event) => {
    event.preventDefault();
    const text = roughResult.value.trim();
    const url = repository.value.trim();
    const revision = commit.value.trim();
    const lean = leanFile.files[0];
    const patch = patchFile.files[0];

    if ((url && !isHTTPSRepository(url)) || (revision && !url)) {
      status.textContent = "Enter an HTTPS repository URL.";
      repository.focus();
      return;
    }
    if (!text && !url && !lean && !patch) {
      status.textContent = "Add result text, a repository URL, a Lean file, or a patch.";
      roughResult.focus();
      return;
    }

    const entries = [
      ["Rough result", text],
      ["Repository", url],
      ["Commit", url ? revision || "Unpinned" : ""],
      ["Lean file", lean?.name],
      ["Patch", patch?.name],
    ];
    fields.replaceChildren();
    for (const [label, value] of entries) {
      if (!value) continue;
      const term = document.createElement("dt");
      const description = document.createElement("dd");
      term.textContent = label;
      description.textContent = value;
      fields.append(term, description);
    }
    receipt.hidden = false;
    status.textContent = "Draft recorded in this tab.";
    receipt.querySelector("h4").focus();
  };
}
