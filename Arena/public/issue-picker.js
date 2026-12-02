import { enhanceAgentChoice } from "./agent-choice.js?v=7";
import { writePreparedBrief } from "./workers-ui.js?v=20";

function publicHandoff(ticket) {
  const brief = new URL(`briefs/${encodeURIComponent(ticket.id)}.txt`, location.href);
  brief.searchParams.set("revision", ticket.revision);
  return `Read ${brief.href} and follow its prompt and roadmap.`;
}

function picker(panel, { eligible, connect, announce }, scoped) {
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
    handoff.value = ready ? publicHandoff(ticket) : "";
    handoff.hidden = !ready;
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
        const row = new Option(scoped ? ticket.title : `${index + 1}. ${ticket.title}`, ticket.id);
        if (ticket.upvotes > 0) row.dataset.upvotes = ticket.upvotes;
        return row;
      });
      select.replaceChildren(...(scoped ? rows : [new Option("Pick for me", "auto"), ...rows]));
      if (tickets.some(ticket => ticket.id === previous)) select.value = previous;
      optionsKey = key;
    }
    select.disabled = !tickets.length || (scoped && !eligible(tickets[0]));
    notice.textContent = message || "";
    paint();
  };
}

export function createTicketPickers(activity, actions) {
  const scoped = activity.cloneNode(true);
  scoped.removeAttribute("id");
  const heading = scoped.querySelector("h3");
  heading.id = "ticket-volunteer-heading";
  scoped.setAttribute("aria-labelledby", heading.id);
  scoped.querySelector("select").id = "status-volunteer-ticket";
  const updateActivity = picker(activity, actions, false);
  const updateScoped = picker(scoped, actions, true);
  return {
    activity: updateActivity,
    status(region, ticket, message) {
      if (!region) return;
      if (scoped.parentElement !== region) region.append(scoped);
      updateScoped([ticket], message);
    },
  };
}
