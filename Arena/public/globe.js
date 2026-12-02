const DAY = 86_400_000;
const PAGE_SIZE = 8;
const fullDate = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeZone: "UTC" });
const monthAndDay = new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", timeZone: "UTC" });
const fullTime = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });
const dayNumber = (value) => Math.floor(Date.parse(value) / DAY);

const kinds = {
  task: ["Ticket proposed", ""],
  revision: ["Ticket revised", ""],
  queued: ["Queued", ""],
  approval: ["Approved for agents", "success"],
  claim: ["Agent assigned", ""],
  report: ["Agent report", ""],
  submission: ["Evidence submitted", "accent"],
  verdict: ["Review recorded", ""],
};
const reviewLabels = {
  accept: ["Accepted", "success"],
  "request-changes": ["Changes requested", "accent"],
  reopen: ["Review reopened", ""],
};
const reportLabels = {
  blocked: ["Agent blocked", ""],
  done: ["Assignment ended", ""],
  "evidence-ready": ["Report without evidence", ""],
};

function safeLink(value) {
  if (!value) return null;
  try {
    const url = new URL(value);
    return url.protocol === "https:" && !url.username && !url.password ? url.href : null;
  } catch {
    return null;
  }
}

function evidenceLabel(href) {
  const { hostname, pathname } = new URL(href);
  if (hostname === "github.com") {
    if (/^\/[^/]+\/[^/]+\/pull\/\d+\/?$/.test(pathname)) return "Pull request ↗";
    if (/^\/[^/]+\/[^/]+\/commit\/[0-9a-f]{7,40}\/?$/i.test(pathname)) return "Commit ↗";
  }
  return "Evidence ↗";
}

export function initGlobe({ request, escape, activityFolders }) {
  const plot = document.querySelector("#globe-plot");
  const date = document.querySelector("#globe-date");
  const dateLabel = document.querySelector("#timeline-date");
  const period = document.querySelector("#globe-window");
  const latest = document.querySelector("#timeline-latest");
  const ticks = document.querySelector("#timeline-ticks");
  const counts = document.querySelector("#frontier-activity-counts");
  const eventList = document.querySelector("#globe-contributors");
  const heading = document.querySelector("#contributors-heading");
  const notice = document.querySelector("#frontier-activity-notice");
  const libraryPanel = document.querySelector("#frontier-library");
  const libraryNotice = document.querySelector("#frontier-library-notice");
  const libraryList = document.querySelector("#frontier-library-commits");
  const pages = document.querySelector("#contribution-pages");
  const previousPage = document.querySelector("#contributions-previous");
  const nextPage = document.querySelector("#contributions-next");
  const pageLabel = document.querySelector("#contributions-page");
  let feed = null;
  let failed = false;
  let selected = null;
  let first = 0;
  let last = 0;
  let subject = null;
  let mounted = false;
  let page = 0;
  let loading = false;
  const rendered = new WeakMap();

  function inSubject(event) {
    return !subject || activityFolders(event).includes(subject);
  }

  function setMarkup(element, html) {
    if (rendered.get(element) !== html) {
      element.innerHTML = html;
      rendered.set(element, html);
    }
  }

  function renderTicks(subjectEvents) {
    const daysPerTick = Math.max(1, Math.ceil((last - first + 1) / 90));
    const bars = Array(Math.ceil((last - first + 1) / daysPerTick)).fill(0);
    for (const event of subjectEvents) {
      const offset = Math.floor((dayNumber(event.date) - first) / daysPerTick);
      if (offset >= 0 && offset < bars.length) bars[offset]++;
    }
    const highest = Math.max(1, ...bars);
    setMarkup(ticks, bars.map((count, offset) => {
      const start = first + offset * daysPerTick;
      const end = Math.min(last, start + daysPerTick - 1);
      const state = start > selected ? "future" : end > selected ? "partial" : "";
      return `<i class="${state}" style="--tick:${Math.round(12 + 88 * count / highest)}%"></i>`;
    }).join(""));
  }

  function renderCounts(events) {
    const totals = new Map();
    let samples = 0;
    for (const event of events) {
      if (event.sample) samples++;
      else totals.set(event.kind, (totals.get(event.kind) ?? 0) + 1);
    }
    const registered = [["task", "Tickets"], ["claim", "Assignments"], ["report", "Reports"], ["submission", "Submissions"], ["verdict", "Reviews"]];
    setMarkup(counts, registered.map(([kind, label]) =>
      `<span class="site-tag">${label} <strong>${feed ? totals.get(kind) ?? 0 : "—"}</strong></span>`).join("") +
      (samples ? `<span class="site-tag" title="${samples} sample events">${samples} sample events</span>` : ""));
  }

  function eventRow(event) {
    const goal = encodeURIComponent(event.goal_id);
    const href = event.kind === "task" ? `#goal-${goal}` :
      event.kind === "revision" ? `#question/${goal}/revision/${event.revision}` : `#roadmap/${goal}/status`;
    const [label, tone] = (event.kind === "verdict" ? reviewLabels[event.detail] :
      event.kind === "report" ? reportLabels[event.detail] : null) ?? kinds[event.kind];
    const login = !event.sample && /^[a-z\d][a-z\d-]{0,38}$/i.test(event.login ?? "") ? event.login : null;
    const name = event.name || event.login;
    const description = login && event.name && event.name !== login ? `${event.name} · ${login}` : name;
    const avatar = login ? `<img src="https://avatars.githubusercontent.com/${encodeURIComponent(login)}?s=52" loading="lazy" alt="">` :
      `<span class="contributor-avatar" aria-hidden="true">${escape(Array.from(name || "A")[0].toUpperCase())}</span>`;
    const evidence = safeLink(event.evidence_url);
    const steps = Number.isInteger(event.completed_steps) && event.total_steps > 0
      ? `${event.completed_steps} of ${event.total_steps} roadmap steps complete` : "";
    const summary = [steps, event.summary].filter(Boolean).join(" · ");
    return `<li class="contributor">
      ${avatar}
      <div class="frontier-event-entry">
        <a class="contributor-task" href="${escape(href)}">${escape(event.title)}</a>
        <span class="frontier-event-byline">${description ? `${escape(description)} · ` : ""}Revision ${event.revision}</span>
      </div>
      <span class="frontier-event-tags"><span class="site-tag contributor-kind${tone ? ` site-tag-${tone}` : ""}">${label}</span>
        ${event.sample ? '<span class="site-tag">Sample</span>' : ""}</span>
      <time class="contributor-count" datetime="${escape(event.date)}" title="${escape(fullTime.format(Date.parse(event.date)))}">${monthAndDay.format(Date.parse(event.date))}</time>
      ${summary || evidence ? `<div class="frontier-event-evidence">
        ${summary ? `<span>${escape(summary)}</span>` : ""}
        ${evidence ? `<a href="${escape(evidence)}" rel="noreferrer">${evidenceLabel(evidence)}</a>` : ""}
      </div>` : ""}
    </li>`;
  }

  function renderLibrary(start, end) {
    const library = feed?.library;
    libraryPanel.hidden = !library;
    if (!library) return;
    const rows = library.commits.filter(event => {
      const day = dayNumber(event.date);
      return day >= start && day <= end;
    });
    const notes = {
      unconfigured: "No Frontier library feed is connected.",
      loading: "Checking the library repository…",
      unavailable: "The Frontier library repository is unavailable.",
      stale: "Showing the last available repository history.",
      ready: rows.length ? "" : "No commits in this period.",
    };
    const scope = safeLink(library.repository_url);
    setMarkup(libraryNotice, [
      scope ? `<a href="${escape(scope)}" rel="noreferrer">${escape(library.repository)}</a> · ${escape(library.path)}` : "",
      notes[library.state],
      library.limited ? "Showing up to 100 recent commits." : "",
    ].filter(Boolean).join(" · "));
    setMarkup(libraryList, rows.map(event =>
      `<li><a href="${escape(safeLink(event.evidence_url) ?? "")}" rel="noreferrer">${escape(event.title)}</a>
        <time datetime="${escape(event.date)}">${monthAndDay.format(Date.parse(event.date))}</time></li>`).join(""));
  }

  function render() {
    const subjectEvents = (feed?.events ?? []).filter(inSubject);
    const start = Math.max(first, selected - Number(period.value) + 1);
    const events = subjectEvents.filter(event => {
      const day = dayNumber(event.date);
      return day >= start && day <= selected;
    });
    heading.textContent = subject ? `Recent Contributions · ${subject.replace(/([a-z])([A-Z])/g, "$1 $2")}` : "Recent Contributions";
    notice.textContent = failed && feed ? "Showing the last available activity." : "";
    notice.hidden = !notice.textContent;
    renderCounts(events);
    renderLibrary(start, selected);
    const pageCount = Math.max(1, Math.ceil(events.length / PAGE_SIZE));
    page = Math.min(page, pageCount - 1);
    const empty = failed ? "Couldn’t load Frontier activity." : feed ? "No Frontier activity in this period." : "Loading Frontier activity…";
    setMarkup(eventList, events.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE).map(eventRow).join("") ||
      `<li class="loading">${empty}</li>`);
    pages.hidden = pageCount < 2;
    previousPage.disabled = page === 0;
    nextPage.disabled = page + 1 >= pageCount;
    const position = `${page + 1} / ${pageCount}`;
    if (pageLabel.textContent !== position) pageLabel.textContent = position;
    if (selected === null) {
      if (failed) dateLabel.textContent = "Dates unavailable";
      return;
    }
    const dates = fullDate.formatRange(new Date(start * DAY), new Date(selected * DAY));
    dateLabel.textContent = dates;
    date.setAttribute("aria-valuetext", dates);
    date.style.setProperty("--position", `${first === last ? 100 : 100 * (selected - first) / (last - first)}%`);
    latest.disabled = selected === last;
    renderTicks(subjectEvents);
  }

  function setDate(day) {
    selected = day;
    date.value = day;
    page = 0;
    render();
  }

  async function refresh(followUp = true) {
    if (loading) return;
    loading = true;
    try {
      const result = await request("api/activity");
      if (result.scope !== "frontier") throw new Error("Frontier activity unavailable");
      const wasLatest = selected === null || selected === last;
      feed = result;
      first = dayNumber(feed.from);
      last = dayNumber(feed.through);
      selected = wasLatest ? last : Math.max(first, Math.min(last, selected));
      date.min = first;
      date.max = last;
      date.value = selected;
      date.disabled = first === last;
      failed = false;
      if (followUp && feed.library?.refreshing) setTimeout(() => refresh(false), 1_500);
    } catch {
      failed = true;
    } finally {
      loading = false;
    }
    render();
  }

  period.addEventListener("change", () => { page = 0; render(); });
  previousPage.addEventListener("click", () => { page--; render(); });
  nextPage.addEventListener("click", () => { page++; render(); });
  date.addEventListener("input", () => setDate(Number(date.value)));
  latest.addEventListener("click", () => setDate(last));

  function show() {
    refresh();
    if (mounted) return;
    mounted = true;
    import("./vendor-globe/physlib-globe.js?v=9").then(({ mountLiteralGlobe }) => {
      mountLiteralGlobe(plot, {
        onSubject: (selection) => {
          const path = typeof selection === "string" ? selection : selection?.path;
          subject = path?.split(/[/.]/)[0] || null;
          page = 0;
          render();
        },
      });
    }).catch(() => {
      plot.innerHTML = '<p class="loading">Couldn’t load the Physlib Globe.</p>';
    });
    setInterval(() => {
      if (!document.hidden && !plot.closest("[hidden]")) refresh();
    }, 30_000);
  }

  return { show };
}
