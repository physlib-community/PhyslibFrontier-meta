import { sampleLibraryPRs, sampleLibraryThrough } from "./sample-library-prs.js?v=2";

const DAY = 86_400_000;
const PAGE_SIZE = 8;
const fullDate = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeZone: "UTC" });
const monthAndDay = new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", timeZone: "UTC" });
const fullTime = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });
const dayNumber = (value) => Math.floor(Date.parse(value) / DAY);

const ACTIVITY_BARS = 18;
const CONTRIBUTION = { merged: ["Merged", "success"], open: ["Open PR", "accent"], draft: ["Draft PR", ""] };
function age(date, now) {
  const seconds = Math.max(0, Math.floor((now - date) / 1000));
  if (seconds < 5) return "Just now";
  if (seconds < 60) return `${seconds}s ago`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ago`;
  return `${Math.floor(seconds / 86400)}d ago`;
}

export function initGlobe({ request, escape, sampleAvatar }) {
  const plot = document.querySelector("#globe-plot");
  const date = document.querySelector("#globe-date");
  const dateLabel = document.querySelector("#timeline-date");
  const period = document.querySelector("#globe-window");
  const latest = document.querySelector("#timeline-latest");
  const ticks = document.querySelector("#timeline-ticks");
  const eventList = document.querySelector("#globe-contributors");
  const heading = document.querySelector("#contributors-heading");
  const sampleLabel = document.querySelector("#contributions-sample");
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
    const person = people.get(key) ?? { name: item.author, latest: 0, prs: new Map() };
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

  function contributorSpark({ name, prs, latestAdditions }, { day, start, end }, allPulls, sample) {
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
    const knownLines = (sample || mergedLines.length > 0) && mergedLines.every(pr => Number.isInteger(pr.additions));
    const periodTotal = knownLines ? `<span class="contributor-total" title="Lines added in recorded merged PRs through this date">${mergedLines.reduce((total, pr) => total + pr.additions, 0).toLocaleString()}</span>` : "";
    const latestTotal = Number.isInteger(latestAdditions) && latestAdditions >= 0
      ? `<sup class="contributor-delta" title="Lines added to this library in the latest PR">+${latestAdditions.toLocaleString()}</sup>` : "";
    return `<span class="contributor-metrics"><span class="contributor-spark" role="img" aria-label="${escape(label)}" title="${escape(title)}">${bars}</span><span class="contributor-additions">${latestTotal}${periodTotal}</span></span>`;
  }

  function contributorRow(person, range, pulls, sample) {
    const { name, latest, status, taskUrl, taskTitle } = person;
    const login = encodeURIComponent(name);
    const avatar = sample ? sampleAvatar(name) : `<img src="https://avatars.githubusercontent.com/${login}?s=52" loading="lazy" alt="">`;
    const author = sample ? `<span class="contributor-name">${escape(name)}</span>`
      : `<a class="contributor-name" href="https://github.com/${login}">${escape(name)}</a>`;
    const [label, tone] = CONTRIBUTION[status];
    const dateText = sample || selected < last ? monthAndDay.format(latest) : age(latest, Date.now());
    const title = escape(taskTitle);
    const task = taskUrl ? `<a class="contributor-task" href="${escape(taskUrl)}" title="${title}">${title}</a>`
      : `<span class="contributor-task" title="${title}">${title}</span>`;
    return `<li class="contributor">${avatar}${author}${task}
      ${contributorSpark(person, range, pulls, sample)}<span class="site-tag contributor-kind contributor-pr-kind${tone ? " site-tag-" + tone : ""}">${label}</span>
      <time class="contributor-count" datetime="${new Date(latest).toISOString()}" title="${escape(fullTime.format(latest))}">${dateText}</time></li>`;
  }

  function render() {
    const sample = feed?.library.state === "unconfigured";
    const pulls = sample ? sampleLibraryPRs : feed?.library.pulls ?? [];
    const subjectEvents = pulls.filter(inSubject);
    const start = Math.max(first, selected - Number(period.value) + 1);
    const range = { day: selected, start: start * DAY, end: (selected + 1) * DAY };
    const people = new Map();
    const sampleGoals = sample && new Set(feed.events.filter(event => event.sample).map(event => event.goal_id));
    for (const pr of subjectEvents) {
      const item = sample && !sampleGoals.has(pr.goalId) ? { ...pr, url: null } : pr;
      recordContribution(people, item, pr.state, range);
    }
    const rows = [...people.values()].sort((left, right) => right.latest - left.latest || left.name.localeCompare(right.name));
    heading.textContent = subject ? `Recent Contributions · ${subject.replace(/([a-z])([A-Z])/g, "$1 $2")}` : "Recent Contributions";
    sampleLabel.hidden = !sample;
    const pageCount = Math.max(1, Math.ceil(rows.length / PAGE_SIZE));
    page = Math.max(0, Math.min(page, pageCount - 1));
    const unavailable = failed || feed?.library.state === "unavailable";
    const loading = !feed || feed.library.state === "loading";
    const empty = unavailable ? "Couldn’t load pull requests." : loading ? "Loading pull requests…" : "No pull requests in this period.";
    setMarkup(eventList, rows.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE).map(person => contributorRow(person, range, pulls, sample)).join("") ||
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
      const sample = feed.library.state === "unconfigured";
      last = dayNumber(sample ? sampleLibraryThrough : feed.through);
      first = sample ? last - 179 : dayNumber(feed.from);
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
