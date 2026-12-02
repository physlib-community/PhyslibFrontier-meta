export function initActivityTickets(panel) {
  const status = panel.querySelector(".activity-ticket-status");
  const list = panel.querySelector(".activity-ticket-list");
  const template = panel.querySelector("template");
  const browse = panel.querySelector(".activity-ticket-heading a");

  return function updateActivityTickets(tickets, { canVolunteer, message }) {
    const previous = Array.from(list.children);
    const existing = new Map(previous.map((row) => [row.dataset.ticketId, row]));
    const focused = list.contains(document.activeElement) ? document.activeElement : null;
    const focusedRow = focused?.closest("li");
    const label = canVolunteer ? "Volunteer your agent" : "Copy prompt";
    const rows = tickets.map((ticket) => {
      const row = existing.get(ticket.id) ?? template.content.firstElementChild.cloneNode(true);
      const link = row.querySelector("a");
      const action = row.querySelector("button");
      const href = `#roadmap/${encodeURIComponent(ticket.id)}/prompt`;
      row.dataset.ticketId = ticket.id;
      if (link.getAttribute("href") !== href) link.setAttribute("href", href);
      if (link.textContent !== ticket.title) link.textContent = ticket.title;
      action.dataset.id = ticket.id;
      action.dataset.action = canVolunteer ? "volunteer-agent" : "copy-prompt";
      if (action.textContent !== label) action.textContent = label;
      return row;
    });

    status.hidden = rows.length > 0;
    if (!rows.length && status.textContent !== message) status.textContent = message;
    list.hidden = rows.length === 0;
    if (rows.length === previous.length && rows.every((row, index) => row === previous[index])) return;

    list.replaceChildren(...rows);
    if (focused) {
      const nearest = rows[Math.min(previous.indexOf(focusedRow), rows.length - 1)];
      const next = rows.includes(focusedRow) ? focused : (nearest?.querySelector(focused.localName) ?? browse);
      next.focus({ preventScroll: true });
    }
  };
}
