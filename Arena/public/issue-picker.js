import { enhanceAgentChoice } from "./agent-choice.js?v=6";
import { agentGuideURL, writePreparedBrief } from "./workers-ui.js?v=17";

export function initIssuePicker({ request, announce }) {
  const select = document.querySelector("#arena-issue");
  const picker = enhanceAgentChoice(select);
  const handoff = document.querySelector("#issue-handoff");
  const copy = document.querySelector("#copy-issue");
  const status = document.querySelector("#issue-status");
  const claimURL = new URL("api/issue-claims", location.href).href;
  let issues = [];
  let pending = false;
  let copying = false;

  function setHandoff(text) {
    handoff.value = text;
    handoff.scrollLeft = 0;
  }

  function issuePrompt(issue, token) {
    if (!token) return `Follow ${agentGuideURL}${issue ? ` for ${issue.url}` : " to get started"}.`;
    const chosenIssue = issue ? ` Issue ${issue.url}.` : "";
    return `Read ${agentGuideURL} and use Arena claim ticket ${token}.${chosenIssue} Claim URL ${claimURL}.`;
  }

  function selectedIssue() {
    return issues.find(({ number }) => String(number) === select.value);
  }

  function showPreview() {
    setHandoff(issuePrompt(selectedIssue()));
  }

  select.addEventListener("change", showPreview);
  copy.addEventListener("click", async () => {
    if (copying) return;
    const issue = selectedIssue();
    copying = true;
    select.disabled = copy.disabled = true;
    picker.refresh();
    const prepared = request("api/issue-claims/invite", { issue_number: issue?.number ?? null }).then(({ token }) => {
      if (!token) throw new Error("Couldn’t prepare an issue claim.");
      return { text: issuePrompt(issue, token) };
    });
    const clipboardWrite = writePreparedBrief(prepared);
    try {
      const { text } = await prepared;
      setHandoff(text);
      try {
        if (!clipboardWrite || !await clipboardWrite) await navigator.clipboard.writeText(text);
        status.textContent = "";
        announce("Copied. Paste it into your agent.");
      } catch {
        handoff.focus();
        handoff.select();
        status.textContent = "Copy the selected prompt and give it to your agent.";
      }
    } catch (error) {
      status.textContent = error.message;
    } finally {
      copying = false;
      select.disabled = copy.disabled = false;
      picker.refresh();
    }
  });

  async function showIssues() {
    if (pending || copying) return;
    pending = true;
    try {
      const feed = await request("api/issues");
      if (copying) return;
      const chosen = select.value;
      issues = [...feed.issues].sort((first, second) => (second.upvotes ?? 0) - (first.upvotes ?? 0));
      select.replaceChildren(new Option("Pick an issue for me", "auto"), ...issues.map(({ number, title, upvotes, claimed_by }) => {
        const option = new Option(`#${number} · ${claimed_by ? `Claimed by ${claimed_by} · ` : ""}${title}`, number);
        if (Number.isSafeInteger(upvotes) && upvotes > 0) option.dataset.upvotes = upvotes;
        option.disabled = Boolean(claimed_by);
        return option;
      }));
      if (issues.some(({ number, claimed_by }) => String(number) === chosen && !claimed_by)) select.value = chosen;
      if (select.value !== chosen) showPreview();
      status.textContent = feed.error && !issues.length ? "Couldn’t load specific issues." : feed.stale ? "Showing cached issues." : "";
    } catch {
      if (!issues.length) status.textContent = "Couldn’t load specific issues.";
    } finally {
      pending = false;
      if (!copying) picker.refresh();
    }
  }

  showPreview();
  handoff.hidden = copy.hidden = false;
  setInterval(() => {
    if (!document.hidden && !copy.closest("[hidden]") && document.activeElement !== handoff) showIssues();
  }, 15_000);
  return showIssues;
}
