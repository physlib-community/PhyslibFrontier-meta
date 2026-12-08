// The Activity view: mounts the Physlib Globe bundle and renders Recent Activity from api/activity.
// Owns the date range, folder filter, sorting and paging of that list, and the planned work it marks on the
// Globe from api/board. It must not compute who gets credit. The server sets each row's author.
const DAY = 86_400_000;
const PAGE_SIZE = 8;
const fullDate = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeZone: "UTC" });
const monthAndDay = new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", timeZone: "UTC" });
const fullTime = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });
const dayNumber = (value) => Math.floor(Date.parse(value) / DAY);

const ACTIVITY_BARS = 18;
const CONTRIBUTION = { merged: ["Merged", "success"], open: ["Open PR", "accent"], draft: ["Draft PR", ""], review: ["In review", "accent"], ticket: ["Ticket", ""] };
// Contribution lines: merged Lean counts its added lines, a roadmap draft or edit the lines it adds,
// a proposal 5, a comment 2, an upvote or endorsement 1. The ticket part comes from the feed's `contributions`.
function contributionLines(ticket, lean) {
  const parts = [[lean, 1, "Lean"], [ticket?.roadmap, 1, "roadmap"], [ticket?.proposals, 5, "proposals"],
    [ticket?.comments, 2, "comments"], [ticket?.votes, 1, "votes"]].filter(([count]) => count > 0);
  return { total: parts.reduce((sum, [count, weight]) => sum + count * weight, 0),
    detail: parts.map(([count, weight, label]) => `${count.toLocaleString()} ${count === 1 && weight > 1 ? label.slice(0, -1) : label}${weight > 1 ? ` ×${weight}` : ""}`).join(" · ") };
}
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
  const sort = document.querySelector("#contributors-sort");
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

  function contributorSpark({ name, prs, latestAdditions, lines }, { day, start, end }, allPulls) {
    const linesTotal = lines?.total ? `<span class="contributor-total" title="Contribution lines: ${escape(lines.detail)}">${lines.total.toLocaleString()}</span>` : "";
    if (!prs) return `<span class="contributor-metrics"><span class="contributor-spark" aria-hidden="true"></span><span class="contributor-additions">${linesTotal}</span></span>`;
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
    const periodTotal = linesTotal;
    const latestTotal = Number.isInteger(latestAdditions) && latestAdditions >= 0
      ? `<sup class="contributor-delta" title="Lines added to this library in the latest PR">+${latestAdditions.toLocaleString()}</sup>` : "";
    return `<span class="contributor-metrics"><span class="contributor-spark" role="img" aria-label="${escape(label)}" title="${escape(title)}">${bars}</span><span class="contributor-additions">${latestTotal}${periodTotal}</span></span>`;
  }

  function contributorRow(person, range, pulls) {
    const { name, latest, status, taskUrl, taskTitle } = person;
    const login = encodeURIComponent(name);
    const [label, tone] = CONTRIBUTION[status];
    const dateText = !latest ? "" : selected < last ? monthAndDay.format(latest) : age(latest, Date.now());
    const title = escape(taskTitle);
    const task = taskUrl ? `<a class="contributor-task" href="${escape(taskUrl)}" title="${title}">${title}</a>`
      : `<span class="contributor-task" title="${title}">${title}</span>`;
    // A Core server account is not a GitHub account, so it gets a generated avatar and no profile link.
    const who = person.generated ? `${identicon(name)}<span class="contributor-name">${escape(name)}</span>`
      : `<img src="https://avatars.githubusercontent.com/${login}?s=52" loading="lazy" alt=""><a class="contributor-name" href="https://github.com/${login}">${escape(name)}</a>`;
    return `<li class="contributor">${who}${task}
      ${contributorSpark(person, range, pulls)}<span class="site-tag contributor-kind contributor-pr-kind${tone ? " site-tag-" + tone : ""}">${label}</span>
      ${latest ? `<time class="contributor-count" datetime="${new Date(latest).toISOString()}" title="${escape(fullTime.format(latest))}">${dateText}</time>` : '<span class="contributor-count"></span>'}</li>`;
  }

  // One row per contributor, built from library.pulls. The feed's `events` are not listed here.
  function render() {
    // The list is the work agents contributed to PhyslibFrontier: one row per contributor, from the library's changes.
    const library = feed?.library.state ?? "loading";
    const pulls = feed?.library.pulls ?? [];
    const start = Math.max(first, selected - Number(period.value) + 1);
    const range = { day: selected, start: start * DAY, end: (selected + 1) * DAY };
    const subjectEvents = pulls.filter(inSubject);
    const people = new Map();
    for (const pr of subjectEvents) recordContribution(people, pr, pr.state, range);
    const merged = name => pulls.reduce((total, pr) => total + (pr.state === "merged" && pr.author === name
      && dayNumber(pr.date) <= selected && Number.isInteger(pr.additions) ? pr.additions : 0), 0);
    // People whose work is on tickets only (votes, comments, proposals, roadmaps) get a row too.
    // Ticket work has no Physlib folder until the ticket is drafted, so these rows are left out of a field filter.
    const tickets = new Map((feed?.contributions ?? []).map(entry => [entry.login.toLowerCase(), entry]));
    if (!subject) {
      for (const [key, entry] of tickets) {
        const latest = entry.latest ? Date.parse(entry.latest) : 0;
        if (people.has(key) || latest >= range.end) continue;
        people.set(key, { name: entry.login, latest, status: "ticket", taskTitle: entry.title ?? "Votes on tickets",
          taskUrl: entry.goal_id ? `./#goal-${entry.goal_id}` : "" });
      }
    }
    // "Most lines added" ranks people by their contribution lines, with Lean counted through the selected date.
    for (const [key, person] of people) person.lines = contributionLines(tickets.get(key), merged(person.name));
    const recent = (left, right) => right.latest - left.latest || left.name.localeCompare(right.name);
    const rows = [...people.values()].sort(sort.value === "lines"
      ? (left, right) => right.lines.total - left.lines.total || recent(left, right) : recent);
    const rowMarkup = person => contributorRow(person, range, pulls);
    const title = "Recent Activity";
    heading.textContent = subject ? `${title} · ${subject.replace(/([a-z])([A-Z])/g, "$1 $2")}` : title;
    const pageCount = Math.max(1, Math.ceil(rows.length / PAGE_SIZE));
    page = Math.max(0, Math.min(page, pageCount - 1));
    const unavailable = failed || library === "unavailable";
    const empty = unavailable ? "Couldn’t load contributions." : !feed || library === "loading" ? "Loading contributions…"
      : "No contributions to PhyslibFrontier in this period.";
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
  sort.addEventListener("change", () => { page = 0; render(); });
  previousPage.addEventListener("click", () => { page--; render(); });
  nextPage.addEventListener("click", () => { page++; render(); });
  date.addEventListener("input", () => setDate(Number(date.value)));
  latest.addEventListener("click", () => setDate(last));

  function show() {
    refresh();
    if (mounted) return;
    mounted = true;
    import("./vendor-globe/physlib-globe.js?v=19").then(({ mountLiteralGlobe }) => {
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
