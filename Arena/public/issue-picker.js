import { enhanceAgentChoice } from "./agent-choice.js?v=7";
import { agentGuideURL, revisionBriefURL, writePreparedBrief } from "./workers-ui.js?v=21";

function publicHandoff(ticket) {
  return `Read ${revisionBriefURL(ticket)} and follow its prompt and roadmap.`;
}

export function createActivityTicketPicker(panel, { eligible, connect, announce }) {
  const select = panel.querySelector("select");
  const handoff = panel.querySelector(".issue-copy input");
  const copy = panel.querySelector("[data-copy-ticket]");
  const notice = panel.querySelector("[data-task-notice]");
  const menu = enhanceAgentChoice(select);
  let choices = [];
  let optionsKey = "";
  let busy = false;

  function selected() {
    return select.value === "auto" ? choices[0] : choices.find(goal => goal.id === select.value);
  }

  function paint() {
    const ticket = selected();
    const ready = ticket && eligible(ticket);
    copy.disabled = !ready || busy;
    handoff.value = ready ? publicHandoff(ticket) : `Follow ${agentGuideURL} to get started.`;
    handoff.scrollLeft = 0;
    menu.refresh();
  }

  select.addEventListener("change", paint);
  copy.addEventListener("click", async () => {
    const ticket = selected();
    if (!ticket || !eligible(ticket) || busy) return;
    busy = true;
    copy.disabled = true;
    try {
      const connection = connect(ticket);
      if (connection) { await connection; return; }
      const line = publicHandoff(ticket);
      try {
        const pending = writePreparedBrief(Promise.resolve({ text: line }));
        if (!pending || !await pending) await navigator.clipboard.writeText(line);
        announce("Copied. Paste it into your agent.");
      } catch {
        handoff.value = line;
        handoff.focus();
        handoff.select();
        notice.textContent = "Copy the selected prompt and give it to your agent.";
      }
    } finally {
      busy = false;
      paint();
    }
  });

  return function update(tickets, message) {
    choices = tickets;
    const key = JSON.stringify(tickets.map(ticket => [ticket.id, ticket.title, ticket.upvotes]));
    if (key !== optionsKey) {
      const previous = select.value;
      const rows = tickets.map((ticket, index) => {
        const row = new Option(`${index + 1}. ${ticket.title}`, ticket.id);
        if (ticket.upvotes > 0) row.dataset.upvotes = ticket.upvotes;
        return row;
      });
      select.replaceChildren(new Option("Pick for me", "auto"), ...rows);
      if (tickets.some(ticket => ticket.id === previous)) select.value = previous;
      optionsKey = key;
    }
    select.disabled = !tickets.length;
    notice.textContent = message || "";
    paint();
  };
}
