import assert from "node:assert/strict";
import { test } from "node:test";
import { filesIn, goalOf, linesOf, linkOf, megabytes, openLibrary, outsideLinks, parents, parseAddress, search, total } from "./library.js";

const file = (path, more = {}) => ({ path, title: null, results: 0, definitions: 0, changed: null, ...more });
const library = openLibrary({
  files: [
    file("PhyslibFrontier/Waves/KleinGordon.lean", { title: "The Klein-Gordon equation", results: 2, definitions: 1, changed: 20 }),
    file("PhyslibFrontier/Atoms/Hydrogen.lean", { results: 1, changed: 30 }),
    file("README.md"),
  ],
  names: [["Klein.solution_unique", 0, 12, "theorem"], ["Klein.mass", 0, 4, "def"], ["Atom.mass", 1, 3, "lemma"]],
});

test("folders, and what they hold together", () => {
  const top = library.folders.get("");
  assert.deepEqual([top.folders.map(({ name }) => name), top.files.map(({ path }) => path)], [["PhyslibFrontier"], ["README.md"]]);
  assert.deepEqual(library.folders.get("PhyslibFrontier").folders.map(({ path }) => path), ["PhyslibFrontier/Atoms", "PhyslibFrontier/Waves"]);
  assert.deepEqual(total(filesIn(library.folders.get("PhyslibFrontier"))), { files: 2, results: 3, definitions: 1, changed: 30 });
  assert.deepEqual(parents("a/b/c"), ["a", "a/b"]);
  assert.equal(library.folders.get("nothing"), undefined);
});

test("a name leads to its result, by its end only when no other ends so", () => {
  const solution = "#library/PhyslibFrontier/Waves/KleinGordon.lean:Klein.solution_unique";
  assert.equal(linkOf(library, "Klein.solution_unique"), solution);
  assert.equal(linkOf(library, "solution_unique"), solution);
  assert.equal(linkOf(library, "mass"), null);
  assert.equal(linkOf(library, "PhyslibFrontier.Atoms.Hydrogen"), "#library/PhyslibFrontier/Atoms/Hydrogen.lean");
  assert.equal(linkOf(library, "constructor"), null);
});

test("addresses", () => {
  const at = (path, more = {}) => ({ path, from: 0, to: 0, read: false, name: "", ...more });
  assert.deepEqual(parseAddress(""), at(""));
  assert.deepEqual(parseAddress("a/B.lean"), at("a/B.lean"));
  assert.deepEqual(parseAddress("a/B.lean:12"), at("a/B.lean", { from: 12, to: 12 }));
  assert.deepEqual(parseAddress("a/B.lean:20-12"), at("a/B.lean", { from: 12, to: 20 }));
  assert.deepEqual(parseAddress("a/B.lean:read"), at("a/B.lean", { read: true }));
  assert.deepEqual(parseAddress("a/B.lean:Klein.mass"), at("a/B.lean", { read: true, name: "Klein.mass" }));
  assert.equal(goalOf("Questions/ice.md"), "#question/ice");
  assert.equal(goalOf("Papers/2104.14555/links.jsonl"), "#paper/2104.14555");
  assert.equal(goalOf("PhyslibFrontier/Questions/a.lean"), null);
});

test("the same place on the Core server and the mirror", () => {
  const links = outsideLinks({ core: "https://core.test/", mirror: "https://mirror.test/lib" });
  assert.equal(links.file("a b/C.lean", 12), "https://core.test/plugins/gitiles/PhyslibFrontier/+/refs/heads/main/a%20b/C.lean#12");
  assert.equal(links.mirrorFile("C.lean", 12, 20), "https://mirror.test/lib/blob/main/C.lean#L12-L20");
  assert.equal(links.mirrorFile("C.lean", 12, 12), "https://mirror.test/lib/blob/main/C.lean#L12");
  assert.equal(links.pathOf(links.file("a b/C.lean", 12)), "a b/C.lean");
  assert.equal(links.pathOf("https://core.test/other"), null);
  assert.equal(links.commit("abc"), "https://core.test/q/abc");
  assert.equal(links.clone, "git clone https://core.test/PhyslibFrontier");
  assert.equal(megabytes(7_229_438), "7.2 MB");
});

test("searching puts the closest names first", () => {
  assert.deepEqual(search(library, "mass").names.map(({ full }) => full), ["Atom.mass", "Klein.mass"]);
  assert.deepEqual(search(library, "klein equation").files.map(({ path }) => path), ["PhyslibFrontier/Waves/KleinGordon.lean"]);
  assert.deepEqual(search(library, "hydrogen").files.length, 1);
  assert.deepEqual(search(library, "h"), { names: [], files: [] });
});

test("a file's lines, with a comment's colour on each of its lines", () => {
  assert.deepEqual(linesOf("/- a\nb -/\n\nx\n", true), [[{ text: "/- a", kind: "comment" }], [{ text: "b -/", kind: "comment" }], [], [{ text: "x", kind: null }]]);
  assert.equal(linesOf("a\n\nb", false).length, 3);
  assert.deepEqual(linesOf("", false), []);
});
