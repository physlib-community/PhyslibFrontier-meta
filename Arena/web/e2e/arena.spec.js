import { expect, test } from "@playwright/test";

// The whole site in a browser, on made-up answers from the server.
const question = {
  id: "ice", title: "Why does ice float?", url: "https://core.test/ice", history_url: "https://core.test/log", status: "ongoing",
  text: "# Why does ice float?\n\nDensity <img src=x onerror=alert(1)> $\\rho$.", scratchpad: null,
  evidence: { "Basic.md": true }, files: { "Basic.md": "It is **less dense**." },
};
const answers = {
  activity: { changes: [], submissions: [] }, questions: { questions: [question] }, directions: { directions: [] }, papers: { papers: [] },
  leaderboard: { periods: [
    { name: "week", label: "This week", writing: [{ login: "ada", count: 3 }], reviewing: [] },
    { name: "all", label: "All time", writing: [{ login: "ada", count: 9 }, { login: "grace", count: 1 }], reviewing: [{ login: "alan", count: 4 }] },
  ] },
  votes: { votes: {}, mine: {}, folders: {} }, comments: { comments: [] }, "questions/ice": question,
  "submissions/mine": { submissions: [] }, "reviewer-keys/mine": { keys: [] },
  "reviewer-keys/setup": { servers: [], max_keys: 5, max_daily: 50, consent: {}, consent_version: 1 },
};

async function open(page, hash, user = null) {
  const posts = [];
  await page.route("**/api/**", (route) => {
    const name = new URL(route.request().url()).pathname.slice("/api/".length);
    if (route.request().method() === "POST") {
      posts.push([name, route.request().postDataJSON()]);
      return route.fulfill({ json: {} });
    }
    const answer = name === "state" ? { user, sign_in: true, submissions_open: true } : answers[name];
    return answer ? route.fulfill({ json: answer }) : route.fulfill({ status: 404, json: { error: "Not found." } });
  });
  await page.goto(`/#${hash}`);
  return posts;
}

test("a menu opens on pointing at its tab, and goes to a page", async ({ page }) => {
  await open(page, "home");
  await page.locator("summary", { hasText: "About" }).hover();
  await page.locator("#arena-nav").getByRole("link", { name: "Overview" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Overview" })).toBeVisible();
  await expect(page.locator(".nav-menu[open]")).toHaveCount(0);
});

test("the phone menu goes to a page", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 800 });
  await open(page, "home");
  await page.getByRole("button", { name: "Open the menu" }).click();
  await page.locator("#phone-nav").getByRole("link", { name: "Workflow" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Workflow" })).toBeVisible();
  await expect(page.locator("#phone-nav")).toHaveCount(0);
});

test("signing in comes back to the page it was asked for on", async ({ page }) => {
  await open(page, "question/ice");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("link", { name: "Continue to GitHub" })).toHaveAttribute("href", "/auth/github/start?return=%23question%2Fice");
});

test("a goal's page shows its evidence, and its text never as HTML", async ({ page }) => {
  await open(page, "question/ice");
  await expect(page.locator(".evidence-md strong")).toHaveText("less dense");
  await expect(page.locator(".goal-question")).toContainText("<img src=x onerror=alert(1)>");
  await expect(page.locator("main img")).toHaveCount(0);
  await expect(page.locator(".goal-question .katex")).toBeVisible();
});

test("proposing a goal", async ({ page }) => {
  const posts = await open(page, "submit", { login: "ada", maintainer: false });
  await expect(page.getByLabel("Title")).toBeFocused();
  await page.getByLabel("Title").fill("Why is the sky blue?");
  await page.getByText("electromagnetism").click();
  await page.getByLabel("Proposal").fill("Scattering.");
  await page.getByRole("button", { name: "Post proposal" }).click();
  await expect(page.getByRole("status").first()).toHaveText("Thank you. Your submission is waiting for a maintainer.");
  await expect(page).toHaveURL(/#mine$/);
  expect(posts).toEqual([["submissions", { kind: "question", title: "Why is the sky blue?", text: "Scattering.\n\nPhyslib folder: electromagnetism" }]]);
});

test("the top contributors for the period chosen", async ({ page }) => {
  await open(page, "home");
  const writing = page.getByRole("list", { name: "Writing" });
  await expect(writing.getByRole("listitem")).toHaveText(["@ada3 changes"]);
  await expect(page.getByRole("heading", { name: "Reviewing" })).toBeVisible();
  await expect(page.getByText("No one yet.")).toBeVisible();
  await page.getByRole("button", { name: "All time" }).click();
  await expect(writing.getByRole("listitem")).toHaveText(["@ada9 changes", "@grace1 change"]);
  await expect(page.getByRole("list", { name: "Reviewing" }).getByRole("link", { name: "@alan" })).toHaveAttribute("href", "https://github.com/alan");
});

test("light and dark are remembered", async ({ page }) => {
  await open(page, "home");
  await page.getByRole("button", { name: "Switch to dark mode" }).click();
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
});

test("choosing what runs the writer, with the pointer and the keyboard", async ({ page }) => {
  await open(page, "home");
  const picker = page.getByRole("button", { name: /What runs the writer/ });
  await picker.click();
  await page.getByRole("option", { name: "ChatGPT subscription" }).click();
  await expect(page.getByText("physlib-frontier work --agent codex --loop")).toBeVisible();
  await expect(picker).toBeFocused();
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("End");
  await page.waitForTimeout(250);   // the pointer still rests on the list, and must not take the choice back
  await page.keyboard.press("Enter");
  await expect(page.getByText("physlib-frontier work --agent api --loop")).toBeVisible();
  await picker.click();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("listbox")).toHaveCount(0);
  await picker.click();
  await page.getByRole("heading", { level: 1 }).click();
  await expect(page.getByRole("listbox")).toHaveCount(0);
  await page.reload();
  await expect(picker).toHaveText("Anthropic API key");
});

test("the workflow's stages, a page at a time", async ({ page }) => {
  const now = Date.now() / 1000;
  const changes = Array.from({ length: 25 }, (_, index) => ({
    number: 100 + index, subject: `Change ${index}`, url: "https://core.test/c", status: "merged", task: "bump", author: "Ada",
    created: now - index * 60, updated: now - index * 60, merged: now - index * 60, uploaded: true, events: null,
  }));
  await open(page, "workflow");
  await page.route("**/api/activity", (route) => route.fulfill({ json: { changes, submissions: [] } }));
  await page.route("**/api/activity/*", (route) => route.fulfill({ json: { events: [{ at: now, kind: "merged", text: "Merged by the reviewer" }] } }));
  await page.reload();
  await expect(page.getByRole("link", { name: "Why does ice float?" })).toBeVisible();
  await page.getByRole("button", { name: /Merged this week/ }).click();
  await expect(page.getByText("1–10 of 25")).toBeVisible();
  await page.getByRole("button", { name: "Page 3" }).click();
  await expect(page.getByText("21–25 of 25")).toBeVisible();
  await expect(page.getByRole("button", { name: "Next page" })).toBeDisabled();
  await page.getByRole("button", { name: "Log of change 124" }).click();
  await expect(page.getByText("Merged by the reviewer")).toBeVisible();
});

test("the pages of About, and an old link to a handbook's page", async ({ page }) => {
  const text = "# Naming things\n\nUse good names.";
  answers.reviewing = { available: true, physlib_exclude: [], prompts: [],
    handbooks: [{ name: "Code", used_for: "every change", pages: [{ name: "Naming.md", source: "physlib", text, url: "https://g.test/a", edit_url: "https://g.test/b" }, { name: "Proofs.md", source: "physlib", text: "# Proofs\n\nKeep them short.", url: "https://g.test/a", edit_url: "https://g.test/b" }] }],
    ci: [{ name: "10-copyright", checks: "Every file has a header. Nothing else.", url: "https://g.test/c", origin: "New" }] };
  await open(page, "reviewing/Code%3ANaming.md");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Naming things");
  await page.getByRole("link", { name: "Next → Proofs" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Proofs");
  await page.getByRole("link", { name: "← Handbooks" }).click();
  await expect(page.getByRole("link", { name: /^Naming Use full names/ })).toBeVisible();
  await page.locator("main").getByRole("link", { name: "How review works" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("How review works");
  await page.getByRole("link", { name: /Technical details/ }).click();
  await expect(page.getByText("Nothing else.")).toBeHidden();
  await page.getByText("10-copyright").click();
  await expect(page.getByText("Nothing else.")).toBeVisible();
});

test("goals: search, filter, and going back to the list", async ({ page }) => {
  answers.directions = { directions: [{ id: "tidy", title: "Tidy spacetime", url: "https://core.test/tidy", status: "ongoing", text: "# Tidy spacetime\n\nMetrics." }] };
  await open(page, "goals");
  await expect(page.getByText("2 goals")).toBeVisible();
  await page.getByRole("searchbox", { name: "Search goals" }).fill("metrics");
  await expect(page.locator(".goal-row")).toHaveCount(1);
  await page.getByRole("button", { name: "Clear filters" }).click();
  await page.getByRole("button", { name: /Goal type/ }).click();
  await page.getByRole("option", { name: "Questions" }).click();
  await expect(page.locator(".goal-row")).toHaveCount(1);
  await page.getByRole("button", { name: "Work on this" }).click();
  await expect(page.getByText("physlib-frontier work --question ice")).toBeVisible();
  await page.locator(".goal-row").getByRole("link", { name: "Why does ice float?" }).click();
  await page.getByRole("link", { name: "← All goals" }).click();
  await expect(page.locator(".goal-row")).toHaveCount(1);   // the filter is as it was
});

test("the Maintainer page: what waits, and asking for another review", async ({ page }) => {
  const at = Math.floor(Date.now() / 1000) - 3600;
  const sentBack = { number: 7, subject: "Add question: Why is the sky blue", url: "https://core.test/7", kind: "Add question", status_text: "Sent back", updated: at, events: [] };
  answers["submissions/pending"] = { can_approve: true, submissions: [], stuck: [sentBack],
    needs_person: [{ number: 8, subject: "Prove it", url: "https://core.test/8", kind: "Question", author: "bo", patch_set: 2, updated: at, why: "It gave up.", asked: null }] };
  answers.people = { people: [{ login: "bo", roles: ["User"], proposals: 0, approved: 0, votes: 1, comments: 0, reviewer_keys: 0, changes: 3, trusted: false }] };
  answers["reviewer-keys/all"] = { keys: [{ owner: "bo", provider: "openai", scope: "own", daily_limit: 5, reviews_today: 1, total_reviews: 2, named: false, state: "working", usable: true, created_at: at }] };
  const posts = await open(page, "maintainer", { login: "ada", maintainer: true });
  await expect(page.getByRole("link", { name: "Maintainer: 2 waiting for you" })).toBeVisible();
  await page.getByRole("button", { name: "Withdraw" }).click();
  expect(posts).toEqual([]);   // it asks once more
  await page.getByRole("button", { name: "Withdraw it: click again" }).click();
  await page.getByRole("button", { name: "Review again" }).last().click();
  await page.getByRole("button", { name: "Make trusted" }).click();
  await expect.poll(() => posts).toEqual([["stuck", { number: 7, action: "withdraw" }], ["review-again", { number: 8 }], ["trusted", { login: "bo", trusted: true }]]);
  await expect(page.getByText("1 key from 1 person")).toBeVisible();
});

test("the library: its numbers, a file's source and lines, reading it, and searching", async ({ page }) => {
  const path = "PhyslibFrontier/Waves/Basic.lean";
  const text = "/-! # Waves -/\n/-- A wave. -/\ntheorem wave : True := by\n  trivial\n";
  answers.code = { commit: "abc", error: null, names: [["Waves.wave", 0, 3, "theorem"]],
    files: [{ path, title: "Waves", size: 80, lines: 4, results: 1, definitions: 0, changed: 1760000000, commit: "abc" }],
    stats: { lines: 4, results: 1, definitions: 0, unfinished: 0, files: 1, changes: null, updated: 1760000000 },
    download: { packed: 1500000, unpacked: 7200000 } };
  answers["code/file"] = { path, commit: "abc", size: 80, text, blocks: [
    { type: "text", text: "# Waves\n\nSee `Waves.wave`.", line: 1, end: 1 },
    { type: "declaration", kind: "theorem", name: "wave", full: "Waves.wave", private: false, statement: "theorem wave : True", body: ":= by\n  trivial", doc: "A wave.", line: 2, at: 3, end: 4 }] };
  answers["code/search"] = { paths: [path], count: 1 };
  await open(page, "home");
  await page.locator("#arena-nav").getByRole("link", { name: "Library", exact: true }).click();
  await expect(page.getByText("Lemmas and theorems")).toBeVisible();
  await expect(page.getByText("Changes merged")).toHaveCount(0);   // not known
  await page.getByText("Download · 7.2 MB unpacked").click();
  await expect(page.getByRole("link", { name: /Download as .tar.gz/ })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("link", { name: /Download as .tar.gz/ })).toBeHidden();
  await page.getByRole("searchbox", { name: "Find a file or result" }).fill("trivial");
  await page.locator(".found").getByRole("link", { name: /Basic.lean/ }).click();
  await expect(page.locator(".row")).toHaveCount(4);
  await page.getByRole("link", { name: "Line 2", exact: true }).click();
  await page.getByRole("link", { name: "Line 4", exact: true }).click({ modifiers: ["Shift"] });
  await expect(page).toHaveURL(/Basic\.lean:2-4$/);
  await expect(page.locator(".row.picked")).toHaveCount(3);
  await page.getByRole("link", { name: "Read", exact: true }).click();
  await expect(page.getByText(":= by")).toBeHidden();
  await page.locator(".read p").getByRole("link", { name: "Waves.wave" }).click();
  await expect(page.locator(".declaration.picked")).toContainText("A wave.");
});

test("contributing: what the reader wants to do, the commands for their AI, and the form for a paper", async ({ page }) => {
  await open(page, "home");
  await page.locator("#arena-nav").getByRole("link", { name: "Contribute" }).click();
  await expect(page.getByRole("link", { name: "How the Arena works" })).toBeVisible();
  await page.getByText("Use my AI to help formalize physics").click();
  await expect(page).toHaveURL(/#contribute\/ai$/);
  await expect(page.locator(".activity h3")).toHaveText(["Set up", "Write", "Lend the reviewer a key", "Become a trusted reviewer",
    "Write, and review its own changesTrusted reviewers", "ReviewTrusted reviewers"]);
  const picker = page.getByRole("button", { name: /What runs the writer/ });
  await picker.click();
  await page.getByRole("option", { name: "ChatGPT subscription" }).click();
  await expect(page.getByText("physlib-frontier write-review --agent codex --loop")).toBeVisible();
  await picker.click();
  await page.getByRole("option", { name: "local model (Ollama)" }).click();
  await expect(page.getByText(/^Reviewing needs a Claude subscription/)).toHaveCount(2);
  await page.getByRole("radio", { name: /Use my AI/ }).focus();
  await page.keyboard.press("ArrowRight");
  await page.getByRole("link", { name: "Add a paper" }).click();
  await expect(page.getByLabel("arXiv ID or link")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page).toHaveURL(/#contribute\/physics$/);
  await expect(page.getByRole("heading", { name: "Add a paper" })).toBeVisible();
  await page.goto("/#writer");
  await expect(page.getByRole("heading", { name: "Put your AI to work" })).toBeVisible();
});
