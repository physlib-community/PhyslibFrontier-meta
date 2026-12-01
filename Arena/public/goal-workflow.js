import { goalDemo } from "./goal-demo.js?v=1";
import { demoActionsMarkup, initDemoActions } from "./goal-demo-actions.js?v=1";

export function initGoalWorkflow(root, { escape, announce }) {
  const { title, summary, source, discussion, roadmap, tasks, reviewedTaskId, review } = goalDemo;
  const tasksById = new Map(tasks.map((task) => [task.id, task]));
  const levels = new Map();
  const columns = [];
  for (const task of tasks) {
    const level = Math.max(-1, ...task.dependsOn.map((id) => levels.get(id))) + 1;
    levels.set(task.id, level);
    (columns[level] ??= []).push(task);
  }

  const blockers = (task) => task.dependsOn.filter((id) => id !== reviewedTaskId);
  const state = (task) => task.id === reviewedTaskId ? "Reviewed" :
    roadmap.approvedBy && !blockers(task).length ? "Ready" : "Blocked";
  const stateTag = (task) => {
    const label = state(task);
    const tone = { Reviewed: "site-tag-success", Ready: "site-tag-accent", Blocked: "site-tag-warning" }[label];
    return `<span class="site-tag ${tone}">${label}</span>`;
  };
  const prerequisites = (ids) => ids.map((id) => tasksById.get(id).title).join(", ");
  const taskButton = (task, graph) => `<button type="button" class="goal-demo-task" data-workflow-task="${escape(task.id)}"
    ${graph ? "data-roadmap-node" : ""} aria-pressed="false" aria-controls="demo-selected-task">
    ${stateTag(task)}
    <strong>${escape(task.title)}</strong>
    ${graph ? "" : `<small>${task.dependsOn.length ? "Depends on " + escape(prerequisites(task.dependsOn)) : "No prerequisites"}</small>`}
  </button>`;

  function render() {
    root.innerHTML = `
      <header class="goal-demo-header">
        <div class="goal-demo-crumb"><a href="#goals">← All goals</a><span class="site-tag site-tag-accent">Demo goal</span></div>
        <h2 id="demo-goal-title" tabindex="-1">${escape(title)}</h2>
        <p>${escape(summary)}</p>
        <p class="goal-demo-note">Roadmap approval, attempts, checks, and verdicts are simulated.</p>
      </header>

      <div class="goal-demo-context">
        <section class="panel goal-demo-panel">
          <h3>Source</h3>
          <p>${escape(source.statement)}</p>
          <a href="${escape(source.url)}">${escape(source.title)} ↗</a>
        </section>
        <section class="panel goal-demo-panel">
          <h3>Discussion</h3>
          <p>${escape(discussion.note)}</p>
          <a href="${escape(discussion.url)}">${escape(discussion.title)} ↗</a>
        </section>
      </div>

      <section class="panel goal-demo-panel" aria-labelledby="demo-roadmap-title">
        <div class="goal-demo-roadmap-heading">
          <div>
            <h3 id="demo-roadmap-title">Roadmap <span class="site-tag site-tag-success">Approved · Demo</span></h3>
            <p>Revision ${escape(roadmap.revision)} · Drafted by ${escape(roadmap.preparedBy)} · Approved by ${escape(roadmap.approvedBy)}</p>
          </div>
          <div class="goal-demo-toggle" role="group" aria-label="Roadmap view">
            <button class="button" type="button" data-roadmap-view="graph" aria-controls="demo-roadmap-graph" aria-pressed="true">Graph</button>
            <button class="button" type="button" data-roadmap-view="list" aria-controls="demo-roadmap-list" aria-pressed="false">List</button>
          </div>
        </div>
        <p>${escape(roadmap.note)}</p>
        <div id="demo-roadmap-graph" class="goal-demo-graph-scroll" role="group" aria-label="Task dependency graph" tabindex="0">
          <div class="goal-demo-graph">
            <canvas aria-hidden="true"></canvas>
            ${columns.map((column) => `<div class="goal-demo-lane">${column.map((task) => taskButton(task, true)).join("")}</div>`).join("")}
          </div>
        </div>
        <ol id="demo-roadmap-list" class="goal-demo-list" aria-label="Roadmap tasks and prerequisites" hidden>
          ${tasks.map((task) => `<li>${taskButton(task, false)}</li>`).join("")}
        </ol>
        <section class="goal-demo-selection" id="demo-selected-task" aria-labelledby="demo-task-title">
          <div class="goal-demo-selection-heading">
            <div>
              <h4 id="demo-task-title"></h4>
              <p id="demo-task-summary"></p>
            </div>
            <button class="button primary" type="button" id="demo-copy-task">Copy for agent</button>
          </div>
          <p id="demo-task-prerequisites"></p>
          <details id="demo-task-brief">
            <summary>Read the brief</summary>
            <textarea readonly aria-label="Selected task brief" rows="4"></textarea>
          </details>
        </section>
      </section>

      <section class="panel goal-demo-panel" aria-labelledby="demo-review-title">
        <h3 id="demo-review-title">Review trail <span class="site-tag">Demo</span></h3>
        <p>${escape(tasksById.get(reviewedTaskId).title)}</p>
        <ol class="goal-demo-review">
          <li>
            <h4>Agent attempt</h4>
            <p>${escape(review.attempt)}</p>
            <a href="${escape(review.artifactUrl)}">${escape(review.artifactLabel)} ↗</a>
          </li>
          <li>
            <h4>Independent Lean check</h4>
            <p>${escape(review.check)} on the pinned checkout.</p>
            <code>${escape(review.command)}</code>
            <small>${escape(review.toolchain)}</small>
          </li>
          <li>
            <h4>Physicist verdict</h4>
            <p>${escape(review.verdict)}</p>
          </li>
        </ol>
      </section>

      <div class="goal-demo-extras">${demoActionsMarkup}</div>
    `;
  }

  function drawDependencies(graph) {
    const frame = graph.getBoundingClientRect();
    if (!frame.width || !frame.height) return;
    const canvas = graph.querySelector("canvas");
    const scale = window.devicePixelRatio || 1;
    canvas.width = Math.round(frame.width * scale);
    canvas.height = Math.round(frame.height * scale);
    const context = canvas.getContext("2d");
    if (!context) return;
    context.scale(scale, scale);
    context.strokeStyle = getComputedStyle(graph).color;
    context.lineWidth = 1.35;
    const boxes = new Map([...graph.querySelectorAll("[data-roadmap-node]")].map((element) => [
      element.dataset.workflowTask, element.getBoundingClientRect(),
    ]));
    for (const task of tasks) {
      const target = boxes.get(task.id);
      for (const id of task.dependsOn) {
        const prior = boxes.get(id);
        const start = prior.right - frame.left;
        const end = target.left - frame.left - 2;
        const from = prior.top + prior.height / 2 - frame.top;
        const to = target.top + target.height / 2 - frame.top;
        const middle = (start + end) / 2;
        context.beginPath();
        context.moveTo(start, from);
        context.bezierCurveTo(middle, from, middle, to, end, to);
        context.moveTo(end - 4, to - 3);
        context.lineTo(end, to);
        context.lineTo(end - 4, to + 3);
        context.stroke();
      }
    }
  }

  let mounted = false;
  function mount() {
    render();
    const graphView = root.querySelector("#demo-roadmap-graph");
    const listView = root.querySelector("#demo-roadmap-list");
    const graph = graphView.querySelector(".goal-demo-graph");
    const briefDisclosure = root.querySelector("#demo-task-brief");
    const brief = briefDisclosure.querySelector("textarea");
    const copy = root.querySelector("#demo-copy-task");
    const taskButtons = root.querySelectorAll("[data-workflow-task]");
    const viewButtons = root.querySelectorAll("[data-roadmap-view]");

    function selectTask(task) {
      const waiting = blockers(task);
      for (const button of taskButtons) {
        button.setAttribute("aria-pressed", String(button.dataset.workflowTask === task.id));
      }
      root.querySelector("#demo-task-title").textContent = task.title;
      root.querySelector("#demo-task-summary").textContent = task.summary;
      root.querySelector("#demo-task-prerequisites").textContent = waiting.length ? `Waiting for ${prerequisites(waiting)}.` :
        task.dependsOn.length ? `Prerequisite reviewed: ${prerequisites(task.dependsOn)}.` : "No prerequisites.";
      copy.hidden = state(task) !== "Ready";
      brief.value = task.brief;
    }

    function showRoadmap(mode) {
      graphView.hidden = mode !== "graph";
      listView.hidden = mode !== "list";
      for (const button of viewButtons) {
        button.setAttribute("aria-pressed", String(button.dataset.roadmapView === mode));
      }
      if (mode === "graph") drawDependencies(graph);
    }

    for (const button of taskButtons) {
      button.addEventListener("click", () => selectTask(tasksById.get(button.dataset.workflowTask)));
    }
    for (const button of viewButtons) {
      button.addEventListener("click", () => showRoadmap(button.dataset.roadmapView));
    }
    copy.addEventListener("click", async () => {
      const text = brief.value;
      try {
        await navigator.clipboard.writeText(text);
        announce("Task brief copied.");
      } catch {
        if (brief.value !== text) return;
        briefDisclosure.open = true;
        brief.focus();
        brief.select();
        announce("Copy the selected task brief.");
      }
    });

    selectTask(tasks.find((task) => state(task) === "Ready") ?? tasks[0]);
    showRoadmap(matchMedia("(max-width: 680px)").matches ? "list" : "graph");
    new ResizeObserver(() => drawDependencies(graph)).observe(graph);
    initDemoActions(root);
    mounted = true;
  }

  return {
    show() {
      if (!mounted) mount();
      root.querySelector("#demo-goal-title").focus({ preventScroll: true });
      root.scrollIntoView({ block: "start" });
    },
  };
}
