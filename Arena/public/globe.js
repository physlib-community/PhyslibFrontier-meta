const DAY = 86_400_000;
const PAGE_SIZE = 8;
const fullDate = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeZone: "UTC" });
const monthAndDay = new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", timeZone: "UTC" });
const fullTime = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });
const dayNumber = (value) => Math.floor(Date.parse(value) / DAY);

const ACTIVITY_BARS = 18;
const CONTRIBUTION = { merged: ["Merged", "success"], open: ["Open PR", "accent"], draft: ["Draft PR", ""], review: ["In review", "accent"] };
// Arena events recorded by this Arena: [label, site-tag tone].
const ARENA_EVENT = {
  task: ["Proposed", ""], revision: ["Revised", ""], queued: ["Queued", "accent"], claim: ["Claimed", ""],
  report: ["Report", ""], submission: ["Submitted", "accent"], verdict: ["Decision", ""],
};
// A Lean change on the Core server, by where its review stands.
const CHANGE = { merged: ["Merged", "success"], passed: ["Passed review", "success"], blocked: ["Changes needed", "warning"],
  "in-review": ["In review", ""], abandoned: ["Abandoned", ""] };
const VERDICT = { accept: ["Accepted", "success"], "request-changes": ["Changes requested", "warning"], reopen: ["Reopened", "warning"] };
function age(date, now) {
  const seconds = Math.max(0, Math.floor((now - date) / 1000));
  if (seconds < 5) return "Just now";
  if (seconds < 60) return `${seconds}s ago`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ago`;
  return `${Math.floor(seconds / 86400)}d ago`;
}

export function initGlobe({ request, escape, identicon }) {
  const plot = document.querySelector("#globe-plot");
  const date = document.querySelector("#globe-date");
  const dateLabel = document.querySelector("#timeline-date");
  const period = document.querySelector("#globe-window");
  const latest = document.querySelector("#timeline-latest");
  const ticks = document.querySelector("#timeline-ticks");
  const eventList = document.querySelector("#globe-contributors");
  const heading = document.querySelector("#contributors-heading");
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
  let globe = null;
  let frontierKey = "";
  const rendered = new WeakMap();

  // The Globe's Frontier layer: every goal with a roadmap sits in its Physlib folder, one mark per checkpoint.
  // A solid mark is an accepted checkpoint; a ring is one still open.
  async function refreshFrontier() {
    if (!globe) return;
    try {
      const board = await request("api/board");
      const steps = goal => goal.checkpoints?.length ? goal.checkpoints : goal.planned_checkpoints ?? [];
      const goals = board.goals.filter(goal => goal.folder && steps(goal).length).map(goal => ({
        id: goal.id, title: goal.title, folder: goal.folder, href: `#roadmap/${encodeURIComponent(goal.id)}/status`,
        checkpoints: steps(goal).map(step => ({ number: step.checkpoint, title: step.title, accepted: step.state === "accepted" })),
      }));
      const key = JSON.stringify(goals);
      if (key !== frontierKey) {
        frontierKey = key;
        globe.setFrontier(goals);
      }
    } catch { /* The reference map stays as it is until the board can be read again. */ }
  }

  function inSubject(pr) {
    return !subject || pr.folders?.includes(subject);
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

  function recordContribution(people, item, status, { start, end }) {
    const date = Date.parse(item.date);
    if (!item.author || item.author === "GitHub" || !Number.isInteger(item.number) || !(date >= start && date < end)) return;
    const key = item.author.toLowerCase();
    const person = people.get(key) ?? { name: item.author, latest: 0, prs: new Map(), generated: Boolean(item.generated_avatar) };
    const previous = person.prs.get(item.number);
    if (previous?.status === "merged" && status !== "merged") return;
    if (date >= (previous?.date ?? 0)) {
      person.prs.set(item.number, { date, status, additions: item.additions });
    }
    if (date > person.latest || (date === person.latest && status === "merged")) {
      Object.assign(person, {
        latest: date, status, latestAdditions: item.additions,
        taskTitle: item.title, taskUrl: item.url,
      });
    }
    people.set(key, person);
  }

  function contributorSpark({ name, prs, latestAdditions }, { day, start, end }, allPulls) {
    if (!prs) return "";
    const span = Math.max(1, end - start);
    const bins = Array(ACTIVITY_BARS).fill(0);
    let total = 0;
    for (const { date } of prs.values()) {
      if (date < start || date >= end) continue;
      bins[Math.floor((date - start) * bins.length / span)] += 1;
      total += 1;
    }
    const max = Math.max(1, ...bins);
    const label = `${total} ${total === 1 ? "PR" : "PRs"} recorded in this chart’s dates`;
    const title = `${label}. ${fullDate.formatRange(new Date(start), new Date(day * DAY))}`;
    const bars = bins.map(count => `<i${count ? "" : ' class="idle"'} style="--activity:${count ? Math.max(14, Math.round(100 * count / max)) : 0}%" aria-hidden="true"></i>`).join("");
    const mergedLines = allPulls.filter(pr => pr.state === "merged" && pr.author === name && dayNumber(pr.date) <= day);
    const knownLines = mergedLines.length > 0 && mergedLines.every(pr => Number.isInteger(pr.additions));
    const periodTotal = knownLines ? `<span class="contributor-total" title="Lines added in recorded merged PRs through this date">${mergedLines.reduce((total, pr) => total + pr.additions, 0).toLocaleString()}</span>` : "";
    const latestTotal = Number.isInteger(latestAdditions) && latestAdditions >= 0
      ? `<sup class="contributor-delta" title="Lines added to this library in the latest PR">+${latestAdditions.toLocaleString()}</sup>` : "";
    return `<span class="contributor-metrics"><span class="contributor-spark" role="img" aria-label="${escape(label)}" title="${escape(title)}">${bars}</span><span class="contributor-additions">${latestTotal}${periodTotal}</span></span>`;
  }

  function contributorRow(person, range, pulls) {
    const { name, latest, status, taskUrl, taskTitle } = person;
    const login = encodeURIComponent(name);
    const [label, tone] = CONTRIBUTION[status];
    const dateText = selected < last ? monthAndDay.format(latest) : age(latest, Date.now());
    const title = escape(taskTitle);
    const task = taskUrl ? `<a class="contributor-task" href="${escape(taskUrl)}" title="${title}">${title}</a>`
      : `<span class="contributor-task" title="${title}">${title}</span>`;
    // A Core server account is not a GitHub account, so it gets a generated avatar and no profile link.
    const who = person.generated ? `${identicon(name)}<span class="contributor-name">${escape(name)}</span>`
      : `<img src="https://avatars.githubusercontent.com/${login}?s=52" loading="lazy" alt=""><a class="contributor-name" href="https://github.com/${login}">${escape(name)}</a>`;
    return `<li class="contributor">${who}${task}
      ${contributorSpark(person, range, pulls)}<span class="site-tag contributor-kind contributor-pr-kind${tone ? " site-tag-" + tone : ""}">${label}</span>
      <time class="contributor-count" datetime="${new Date(latest).toISOString()}" title="${escape(fullTime.format(latest))}">${dateText}</time></li>`;
  }

  // One row per event this Arena recorded. Seeded sample events are never listed.
  function arenaEventRow(event) {
    const when = Date.parse(event.date);
    const [label, tone] = (event.kind === "verdict" && VERDICT[event.detail]) || (event.kind === "change" && CHANGE[event.detail]) || ARENA_EVENT[event.kind] || ["Update", ""];
    const name = event.login || event.name || "Unsigned contributor";
    const login = event.login && encodeURIComponent(event.login);
    const avatar = login ? `<img src="https://avatars.githubusercontent.com/${login}?s=52" loading="lazy" alt="">` : identicon(name);
    const author = login ? `<a class="contributor-name" href="https://github.com/${login}">${escape(name)}</a>`
      : `<span class="contributor-name">${escape(name)}</span>`;
    const id = encodeURIComponent(event.goal_id);
    const href = event.kind === "task" ? `#goal-${id}` : ["claim", "report", "submission", "verdict", "change"].includes(event.kind) ? `#roadmap/${id}/status` : `#roadmap/${id}`;
    const title = escape(event.title);
    return `<li class="contributor contributor-event">${avatar}${author}<a class="contributor-task" href="${href}" title="${title}">${title}</a>
      <span class="site-tag contributor-kind contributor-pr-kind${tone ? " site-tag-" + tone : ""}">${label}</span>
      <time class="contributor-count" datetime="${escape(event.date)}" title="${escape(fullTime.format(when))}">${selected < last ? monthAndDay.format(when) : age(when, Date.now())}</time></li>`;
  }

  function render() {
    // Pull requests come only from the configured Frontier library feed. Without one,
    // the list shows the events this Arena itself recorded.
    const library = feed?.library.state ?? "loading";
    const arenaOnly = library === "unconfigured";
    const pulls = feed?.library.pulls ?? [];
    const start = Math.max(first, selected - Number(period.value) + 1);
    const range = { day: selected, start: start * DAY, end: (selected + 1) * DAY };
    let subjectEvents, rows, rowMarkup;
    if (arenaOnly) {
      // Arena events carry no library folder, so a Globe field cannot select them.
      // A saved edit is not news: the list shows proposals, claims, submissions and decisions.
      subjectEvents = feed.events.filter(event => !event.sample && event.kind !== "revision" && (!subject || event.folders?.includes(subject)));
      rows = subjectEvents.filter(event => Date.parse(event.date) >= range.start && Date.parse(event.date) < range.end);
      rowMarkup = arenaEventRow;
    } else {
      subjectEvents = pulls.filter(inSubject);
      const people = new Map();
      for (const pr of subjectEvents) recordContribution(people, pr, pr.state, range);
      rows = [...people.values()].sort((left, right) => right.latest - left.latest || left.name.localeCompare(right.name));
      rowMarkup = person => contributorRow(person, range, pulls);
    }
    const title = arenaOnly ? "Recent Arena Activity" : "Recent Contributions";
    heading.textContent = subject ? `${title} · ${subject.replace(/([a-z])([A-Z])/g, "$1 $2")}` : title;
    const pageCount = Math.max(1, Math.ceil(rows.length / PAGE_SIZE));
    page = Math.max(0, Math.min(page, pageCount - 1));
    const unavailable = failed || library === "unavailable";
    const empty = unavailable ? "Couldn’t load pull requests." : !feed || library === "loading" ? "Loading pull requests…"
      : !arenaOnly ? "No pull requests in this period."
      : subject ? "Arena activity is not mapped to Globe fields yet. Clear the field to see all activity."
      : "No Arena activity in this period. Pull requests appear here once a Frontier library feed is connected.";
    setMarkup(eventList, rows.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE).map(rowMarkup).join("") ||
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
      last = dayNumber(feed.through);
      first = dayNumber(feed.from);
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
    import("./vendor-globe/physlib-globe.js?v=15").then(({ mountLiteralGlobe }) => {
      globe = mountLiteralGlobe(plot, {
        onSubject: (selection) => {
          const path = typeof selection === "string" ? selection : selection?.path;
          subject = path?.split(/[/.]/)[0] || null;
          page = 0;
          render();
        },
      });
      refreshFrontier();
    }).catch(() => {
      plot.innerHTML = '<p class="loading">Couldn’t load the Physlib Globe.</p>';
    });
    setInterval(() => {
      if (!document.hidden && !plot.closest("[hidden]")) { refresh(); refreshFrontier(); }
    }, 30_000);
  }

  return { show };
}
