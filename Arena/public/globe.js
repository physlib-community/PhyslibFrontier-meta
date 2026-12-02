const DAY = 86_400_000;
const CONTRIBUTOR_PREVIEW = 8;
const ACTIVITY_BARS = 18;
const LIBRARIES = [
  { id: "core", name: "Physlib" },
  { id: "alpha", name: "PhyslibAlpha" },
  { id: "quantum", name: "QuantumInfo" },
];
const CONTRIBUTION = {
  merged: ["Merged", "success"],
  open: ["Open PR", "accent"],
  draft: ["Draft PR", ""],
  working: ["Agent working", "success"],
  online: ["Agent connected", ""],
  "evidence-ready": ["Agent evidence ready", "accent"],
  blocked: ["", ""],
};
const fullDate = new Intl.DateTimeFormat(undefined, { month: "long", day: "numeric", year: "numeric", timeZone: "UTC" });
const fullTime = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });
const calendarDay = new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", timeZone: "UTC" });
const dayNumber = (value) => Math.floor(Date.parse(value) / DAY);
const subjectName = (value) => value.replace(/([a-z])([A-Z])/g, "$1 $2");

function age(date, now) {
  const seconds = Math.max(0, Math.floor((now - date) / 1000));
  if (seconds < 5) return "Just now";
  if (seconds < 60) return `${seconds}s ago`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ago`;
  return `${Math.floor(seconds / 86400)}d ago`;
}

export function initGlobe({ request, escape, goalTitle = () => null }) {
  const plot = document.querySelector("#globe-plot");
  const date = document.querySelector("#globe-date");
  const dateLabel = document.querySelector("#timeline-date");
  const period = document.querySelector("#globe-window");
  const latest = document.querySelector("#timeline-latest");
  const ticks = document.querySelector("#timeline-ticks");
  const libraryList = document.querySelector("#globe-libraries");
  const contributorList = document.querySelector("#globe-contributors");
  const contributorsHeading = document.querySelector("#contributors-heading");
  const pages = document.querySelector("#contribution-pages");
  const previousPage = document.querySelector("#contributions-previous");
  const nextPage = document.querySelector("#contributions-next");
  const pageLabel = document.querySelector("#contributions-page");
  let feed = null;
  let recent = null;
  let workers = [];
  let literal = null;
  let selected = null;
  let first = 0;
  let last = 0;
  let daysPerTick = 1;
  let subject = null;
  let mounted = false;
  let contributionPage = 0;
  let timelineBusy = false;
  let recentBusy = false;
  let peopleMarkup;
  let windowEvents = [];

  function render() {
    const range = activityWindow();
    const futureEvents = [];
    windowEvents = [];
    if (selected !== null) {
      for (const row of feed?.events ?? []) {
        const when = Date.parse(row.date);
        if (when >= range.start && when < range.end) windowEvents.push(row);
        if (selected !== last && when >= (selected + 1) * DAY && row.declarations) futureEvents.push(row);
      }
    }
    if (feed?.checked_at) literal?.setActivity(windowEvents, futureEvents, feed.events);
    else literal?.setActivity(null);
    libraryList.innerHTML = LIBRARIES.map((scope) => {
      const total = new Set(windowEvents.filter((row) => row.library === scope.id).map((row) => row.number)).size;
      const displayed = feed?.checked_at ? total : "—";
      return `<span class="site-tag library-tag ${scope.id}${total ? " has-merges" : ""}">
        ${scope.name} <strong>${displayed}</strong></span>`;
    }).join("");
    renderPeople(range);
    if (selected === null) return;
    const dates = fullDate.formatRange(new Date(range.start), new Date(selected * DAY));
    dateLabel.textContent = dates;
    date.setAttribute("aria-valuetext", dates);
    date.style.setProperty("--position", `${first === last ? 100 : 100 * (selected - first) / (last - first)}%`);
    for (const [offset, tick] of Array.from(ticks.children).entries()) {
      const startDay = first + offset * daysPerTick;
      const endDay = Math.min(last, startDay + daysPerTick - 1);
      tick.classList.toggle("future", startDay > selected);
      tick.classList.toggle("partial", startDay <= selected && endDay > selected);
    }
    latest.disabled = selected === last;
  }

  function mergedPeople(range) {
    const people = new Map();
    for (const item of windowEvents) {
      if (subject && item.subject !== subject) continue;
      recordContribution(people, item, "merged", range);
    }
    return people;
  }

  function recordContribution(people, item, status, { start, end }) {
    const date = Date.parse(item.date);
    if (!item.author || item.author === "GitHub" || !Number.isInteger(item.number) || !(date >= start && date < end)) return;
    const key = item.author.toLowerCase();
    const person = people.get(key) ?? { name: item.author, latest: 0, prs: new Map() };
    const previous = person.prs.get(item.number);
    if (previous?.status === "merged" && status !== "merged") return;
    if (date >= (previous?.date ?? 0)) {
      person.prs.set(item.number, { date, status, additions: item.additions });
    }
    if (date > person.latest || (date === person.latest && status === "merged")) {
      Object.assign(person, {
        latest: date, status, latestAdditions: item.additions, additionsEstimated: item.additions_estimated,
        taskTitle: item.title, taskUrl: item.url,
      });
    }
    people.set(key, person);
  }

  function currentContext() {
    return !subject && (selected === null || selected === last);
  }

  function recentPeople(people, range) {
    if (currentContext()) {
      for (const item of recent?.items ?? []) {
        if (item.state === "open" || item.state === "draft" || item.state === "merged") recordContribution(people, item, item.state, range);
      }
    }
    const connected = currentContext() ? workers.filter((worker) => worker.online).map((worker) => ({
      name: worker.name,
      status: worker.status,
      latest: Date.parse(worker.updated_at),
      worker: true,
      taskTitle: goalTitle(worker.goal_id),
      taskUrl: `#goal-${encodeURIComponent(worker.goal_id)}`,
    })).filter((worker) => Number.isFinite(worker.latest)) : [];
    return [...connected, ...people.values()].sort((left, right) => right.latest - left.latest || left.name.localeCompare(right.name));
  }

  function contributorTask({ taskTitle, taskUrl, worker }) {
    if (!taskTitle) return "";
    const title = escape(taskTitle);
    if (!taskUrl) return `<span class="contributor-task" title="${title}">${title}</span>`;
    return `<a class="contributor-task${worker ? " worker-goal" : ""}" href="${escape(taskUrl)}" title="${title}">${title}</a>`;
  }

  function activityWindow(now = Date.now()) {
    const day = selected ?? Math.floor(now / DAY);
    const end = Math.min(now, (day + 1) * DAY);
    const start = Math.max(first, day - Number(period.value) + 1) * DAY;
    return { day, start, end };
  }

  function contributorSpark({ name, prs, latestAdditions, additionsEstimated }, { day, start, end }) {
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
    const totals = recent?.contributor_totals;
    const datedTotals = totals && Object.hasOwn(totals, name.toLowerCase()) ? totals[name.toLowerCase()] : [];
    const mergedLines = datedTotals.findLast(([date]) => dayNumber(date) <= day)?.[1] ?? 0;
    const periodTotal = totals
      ? `<span class="contributor-total" title="Estimated total lines added to Physlib through the selected date, from merged PRs">${mergedLines.toLocaleString()}</span>` : "";
    const latestLabel = additionsEstimated ? "Last measured lines added in the latest PR" : "Lines added in the latest PR";
    const latestTotal = Number.isInteger(latestAdditions) && latestAdditions >= 0
      ? `<sup class="contributor-delta" title="${latestLabel}">+${latestAdditions.toLocaleString()}</sup>` : "";
    return `<span class="contributor-metrics"><span class="contributor-spark" role="img" aria-label="${escape(label)}" title="${escape(title)}">${bars}</span><span class="contributor-additions">${latestTotal}${periodTotal}</span></span>`;
  }

  function contributorRow(person, sparkWindow) {
    const { name, worker, latest, status } = person;
    const login = encodeURIComponent(name);
    const avatar = worker
      ? `<span class="contributor-avatar" aria-hidden="true">${escape(Array.from(name.trim())[0]?.toUpperCase() || "A")}</span>`
      : `<img src="https://avatars.githubusercontent.com/${login}?s=52" loading="lazy" alt="">`;
    const nameHTML = worker ? `<span class="contributor-name">${escape(name)}</span>`
      : `<a class="contributor-name" href="https://github.com/${login}">${escape(name)}</a>`;
    const [label, tone] = CONTRIBUTION[status] ?? ["Agent activity", ""];
    const kind = label ? `<span class="site-tag contributor-kind${worker ? "" : " contributor-pr-kind"}${tone ? ` site-tag-${tone}` : ""}">${label}</span>` : "";
    const detail = `${kind}
         <time class="contributor-count" datetime="${new Date(latest).toISOString()}" title="${escape(fullTime.format(latest))}"></time>`;
    return `<li class="contributor">${avatar}${nameHTML}${contributorTask(person)}${contributorSpark(person, sparkWindow)}${detail}</li>`;
  }

  function renderPeople(range = activityWindow()) {
    contributorsHeading.textContent = subject ? `Recent Contributions · ${subjectName(subject)}` : "Recent Contributions";
    const rows = recentPeople(mergedPeople(range), range);
    let empty = "No recorded contributors in this period.";
    if (!feed || feed.refreshing || (currentContext() && (!recent || recent.refreshing))) empty = "Checking contributor activity…";
    else if (!feed.checked_at && recent?.error) empty = "Couldn’t load contributor activity.";
    const pageCount = Math.max(1, Math.ceil(rows.length / CONTRIBUTOR_PREVIEW));
    contributionPage = Math.min(contributionPage, pageCount - 1);
    const start = contributionPage * CONTRIBUTOR_PREVIEW;
    const shown = rows.slice(start, start + CONTRIBUTOR_PREVIEW);
    const now = Date.now();
    const html = shown.map(person => contributorRow(person, range)).join("") || `<li class="loading">${empty}</li>`;
    if (html !== peopleMarkup) {
      contributorList.innerHTML = html;
      peopleMarkup = html;
    }
    pages.hidden = pageCount < 2;
    previousPage.disabled = contributionPage === 0;
    nextPage.disabled = contributionPage >= pageCount - 1;
    const position = `${contributionPage + 1} / ${pageCount}`;
    if (pageLabel.textContent !== position) pageLabel.textContent = position;
    for (const time of contributorList.querySelectorAll("time")) {
      const when = Date.parse(time.dateTime);
      const label = selected !== null && selected < last ? calendarDay.format(when) : age(when, now);
      if (time.textContent !== label) time.textContent = label;
    }
  }

  function setRange() {
    const start = dayNumber(feed.from);
    const end = dayNumber(feed.through);
    if (!Number.isFinite(start) || !Number.isFinite(end) || !feed.checked_at) return;
    const wasLatest = selected === last || selected === null;
    first = start;
    last = end;
    period.querySelector('option[value="180"]').hidden = last - first + 1 < 180;
    selected = wasLatest ? last : Math.max(first, Math.min(last, selected));
    date.min = first;
    date.max = last;
    date.value = selected;
    date.disabled = first === last;
    daysPerTick = Math.ceil((last - first + 1) / 90);
    const counts = new Map();
    for (const row of feed.events) {
      const tick = Math.floor((dayNumber(row.date) - first) / daysPerTick);
      if (!counts.has(tick)) counts.set(tick, new Set());
      counts.get(tick).add(row.number);
    }
    const highest = Math.max(1, ...[...counts.values()].map((rows) => rows.size));
    ticks.innerHTML = Array.from({ length: Math.ceil((last - first + 1) / daysPerTick) }, (_, offset) => {
      const size = counts.get(offset)?.size ?? 0;
      return `<i style="--tick:${Math.round(12 + 88 * size / highest)}%"></i>`;
    }).join("");
  }

  async function refreshTimeline(followUp = true) {
    if (timelineBusy) return;
    timelineBusy = true;
    try {
      feed = await request("api/timeline");
      setRange();
    } catch {
      feed = { ...(feed ?? { events: [], checked_at: null }), error: true, stale: Boolean(feed?.checked_at), refreshing: false };
    } finally {
      timelineBusy = false;
    }
    if (selected === null && feed.error) dateLabel.textContent = "Dates unavailable";
    render();
    if (feed.refreshing && followUp) setTimeout(() => refreshTimeline(false), 1_800);
  }

  async function refreshRecent(followUp = true) {
    if (recentBusy) return;
    recentBusy = true;
    try {
      recent = await request("api/activity");
    } catch {
      recent = { ...(recent ?? { items: [] }), error: true, stale: Boolean(recent?.checked_at), refreshing: false };
    } finally {
      recentBusy = false;
    }
    renderPeople();
    if ((recent.refreshing || recent.additions_refreshing) && followUp) setTimeout(() => refreshRecent(false), 2_000);
  }

  function updateWorkers(online) {
    workers = online;
    refreshPeople();
  }

  function refreshPeople() {
    if (mounted) renderPeople();
  }

  period.addEventListener("change", () => { contributionPage = 0; render(); });
  previousPage.addEventListener("click", () => {
    contributionPage = Math.max(0, contributionPage - 1);
    renderPeople();
  });
  nextPage.addEventListener("click", () => { contributionPage += 1; renderPeople(); });
  date.addEventListener("input", () => { contributionPage = 0; selected = Number(date.value); render(); });
  latest.addEventListener("click", () => { contributionPage = 0; selected = last; date.value = last; render(); });

  function show() {
    if (mounted) return;
    mounted = true;
    refreshTimeline();
    refreshRecent();
    renderPeople();
    import("./vendor-globe/physlib-globe.js?v=8").then(({ mountLiteralGlobe }) => {
      literal = mountLiteralGlobe(plot, {
        onSubject: (selection) => {
          const path = typeof selection === "string" ? selection : selection?.path;
          subject = path?.split(/[/.]/)[0] || null;
          contributionPage = 0;
          render();
        },
      });
      render();
    }).catch(() => {
      plot.innerHTML = '<p class="loading">Couldn’t load the Globe.</p>';
    });
    setInterval(() => {
      if (document.hidden || plot.closest("[hidden]")) return;
      refreshTimeline();
      refreshRecent();
    }, 300_000);
  }

  return { show, updateWorkers, refreshPeople };
}
