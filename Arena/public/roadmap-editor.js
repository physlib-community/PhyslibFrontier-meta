// Converts a roadmap between saved Markdown and the three edit fields (Approach, Steps, Acceptance criteria).
// Owns that round trip and nothing else. It must not validate a roadmap: backend/roadmap_progress.py does.
const fields = [
  {key: "approach", label: "Approach", heading: "Approach", rows: 3, hint: "Which method will you use, and why?"},
  {key: "steps", label: "Numbered steps", heading: "Steps", rows: 6, hint: "1. Identify the inputs.\n2. Use them in the calculation."},
  {key: "criteria", label: "Review criteria", heading: "Acceptance criteria", rows: 3, hint: "What should a reviewer reproduce or compare?"},
];

export function fixtureSteps(tasks) {
  return tasks.map(({title, depends, output}, index) =>
    `${index + 1}. ${title}\n${output}${depends.length ? `\nDepends on ${depends.join(", ")}` : ""}`
  ).join("\n\n");
}

function canonicalText(values) {
  return fields.filter(({key}) => values[key].trim()).map(({key, heading}) =>
    `# ${heading}\n${values[key]}`
  ).join("\n\n");
}

export function startRoadmapEditor(raw = "", fixture) {
  const values = {approach: "", steps: "", criteria: ""};
  if (raw && fixture && raw === fixtureSteps(fixture.tasks)) {
    Object.assign(values, {approach: fixture.approach, steps: raw, criteria: fixture.review});
  } else if (raw) {
    // Only split layouts our form could have written. Other Markdown stays one editable document.
    if (/^ {0,3}(`{3,}|~{3,})/m.test(raw)) return null;
    const headings = [...raw.matchAll(/^# (.+)$/gm)];
    if (!headings.length || headings[0].index !== 0) return null;
    for (const [index, match] of headings.entries()) {
      const field = fields.find(({heading}) => heading === match[1]);
      if (!field || values[field.key]) return null;
      const next = headings[index + 1];
      values[field.key] = raw.slice(match.index + match[0].length + 1, next ? next.index - 2 : raw.length);
    }
    if (canonicalText(values) !== raw) return null;
  }
  return {original: raw, initial: {...values}, values};
}

export function roadmapText(editor) {
  return fields.every(({key}) => editor.values[key] === editor.initial[key]) ? editor.original : canonicalText(editor.values);
}

export function roadmapInputs(editor, raw, escape) {
  if (!editor) return `<label>Roadmap (Markdown)<textarea data-roadmap-start name="roadmap" maxlength="1000000" rows="14">${escape(raw)}</textarea></label>`;
  return `<textarea name="roadmap" hidden>${escape(roadmapText(editor))}</textarea>
    ${fields.map(({key, label, hint, rows}) => `<label>${label}<textarea data-roadmap-field="${key}" ${key === "approach" ? "data-roadmap-start" : ""} maxlength="1000000" rows="${rows}" placeholder="${escape(hint)}">${escape(editor.values[key])}</textarea></label>`).join("")}`;
}
