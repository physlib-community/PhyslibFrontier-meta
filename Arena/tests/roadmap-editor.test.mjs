import test from "node:test";
import assert from "node:assert/strict";
import { fixtureSteps, roadmapText, startRoadmapEditor } from "../public/roadmap-editor.js";
import { previewRoadmaps } from "../public/preview-roadmaps.js";

test("fixture editor preserves original numbered text until a roadmap field changes", () => {
  for (const fixture of Object.values(previewRoadmaps)) {
    const original = fixtureSteps(fixture.tasks);
    const editor = startRoadmapEditor(original, fixture);
    assert.deepEqual(editor.values, {approach: fixture.approach, steps: original, criteria: fixture.review});
    assert.equal(roadmapText(editor), original);
    editor.values.criteria += "\nCheck the units.";
    const saved = roadmapText(editor);
    assert.deepEqual(startRoadmapEditor(saved, fixture).values, editor.values);
  }
});

test("blank fields write no placeholder text or headings", () => {
  const editor = startRoadmapEditor();
  assert.equal(roadmapText(editor), "");
  editor.values.steps = "1. Calculate the limit.\n2. Compare both orders.\n";
  editor.values.criteria = "  Use independent estimates.";
  const stored = roadmapText(editor);
  assert.deepEqual(startRoadmapEditor(stored).values, editor.values);
});

test("unrecognized Markdown stays raw, including tabs, arbitrary headings and fenced examples", () => {
  for (const raw of ["# Alternative approach\nPreserve this existing text.", "A plain plan\r\n\t1. A step", "# Steps\n1. Model\n\n# Appendix\nText", "# Approach\n```md\n\n# Steps\nLiteral\n```"]) {
    assert.equal(startRoadmapEditor(raw), null);
  }
});
