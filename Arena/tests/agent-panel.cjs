const assert = require("node:assert/strict");
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || "playwright");

// Run against a read-only worked-example board and, optionally, the archived Activity site.
const [base, archive] = process.argv.slice(2);
if (!base) throw new Error("Pass the URL of a read-only Arena with the worked tickets.");

async function measures(panel) {
  return panel.evaluate(node => {
    const style = getComputedStyle(node);
    const intro = node.querySelector(".issue-picker-intro").getBoundingClientRect();
    const form = node.querySelector(".issue-picker-form").getBoundingClientRect();
    const height = selector => node.querySelector(selector).getBoundingClientRect().height;
    return {
      background: style.backgroundColor, padding: style.padding, gap: style.gap,
      heading: getComputedStyle(node.querySelector("h3")).fontSize,
      stacked: form.top >= intro.bottom,
      trigger: height(".agent-choice-trigger"), field: height(".issue-copy input"), button: height(".issue-copy button"),
    };
  });
}

(async () => {
  const browser = await chromium.launch({ channel: "chrome" });
  try {
    for (const width of [1440, 390]) {
      const context = await browser.newContext({ viewport: { width, height: 900 }, permissions: ["clipboard-read","clipboard-write"] });
      const page = await context.newPage();
      const errors = [];
      page.on("pageerror", error => errors.push(error.message));
      page.setDefaultTimeout(8000);
      await page.goto(new URL("#activity", base).href);
      const panel = page.locator("#activity-ticket");
      const menu = panel.getByRole("button", { name: /Pick for me/ });
      const confirm = panel.getByRole("button", { name: "Copy for your agent" });
      await confirm.waitFor();
      await menu.click();
      const options = panel.getByRole("option");
      const titles = await options.allTextContents();
      assert.equal(titles[0], "Pick for me");
      assert(titles.length >= 4, "At least three ranked native tickets should be available.");
      for (let i = 1; i < titles.length; i++) assert(titles[i].startsWith(i + ". "));
      await options.nth(2).click();
      const input = panel.getByRole("textbox");
      const handoff = await input.inputValue();
      await confirm.click();
      await page.waitForFunction(async expected => await navigator.clipboard.readText() === expected, handoff);
      const match = /^Read (\S+) (?:and follow its prompt and roadmap\.|for checkpoint (\d+) of the saved roadmap\.)$/.exec(handoff);
      assert(match, "Activity should copy a public ticket or checkpoint brief.");
      const brief = new URL(match[1]);
      const id = /\/briefs\/([^/]+)\.txt$/.exec(brief.pathname)[1];
      const checkpoint = match[2] ?? null;
      assert.equal(brief.origin, new URL(base).origin);
      const board = await page.request.get(new URL("api/board", base).href);
      assert(board.ok());
      const goal = (await board.json()).goals.find(goal => goal.id === id);
      assert(goal, "Activity should copy a brief for a current board ticket.");
      assert.equal(brief.searchParams.get("revision"), String(goal.revision));
      assert.equal(brief.searchParams.get("checkpoint"), checkpoint);
      assert((await page.request.get(brief.href)).ok());
      assert.equal(await panel.locator("select").inputValue(), id);
      if (archive) {
        const historical = await context.newPage();
        await historical.goto(new URL("#activity", archive).href);
        const old = historical.locator(".panel.issue-picker").first();
        await old.locator(".issue-copy button").waitFor();
        const prior = await measures(old);
        const current = await measures(panel);
        assert.deepEqual(current, prior, "Match the archived layout, shared controls and typography.");
        await historical.close();
      }
      await page.goto(new URL("#roadmap/" + id + "/status", base).href);
      const status = page.locator(".ticket-results");
      const action = checkpoint ? `Volunteer your agent for checkpoint ${checkpoint}` : "Volunteer your agent";
      await status.getByRole("button", { name: action, exact: true }).click();
      const dialog = page.getByRole("dialog", { name: "Volunteer your agent" });
      const statusHandoff = await dialog.getByRole("textbox", { name: "Text for your agent" }).inputValue();
      assert(statusHandoff.endsWith("Saved brief: " + brief.href));
      if (checkpoint) {
        assert(statusHandoff.startsWith(handoff + "\n"));
        const blocked = status.locator(".checkpoint-row").filter({ hasText: "Waiting for prerequisites" });
        assert(await blocked.count(), "The worked roadmap should include a dependent checkpoint.");
        assert.equal(await blocked.getByRole("button", { name: /Volunteer your agent/ }).count(), 0);
      }
      await dialog.getByRole("button", { name: "Copy", exact: true }).click();
      await page.waitForFunction(async expected => await navigator.clipboard.readText() === expected, statusHandoff);
      await page.goto(new URL("#roadmap/preview-null-cone/status", base).href);
      await status.locator("#status-preview-null-cone").waitFor();
      assert.equal(await status.getByRole("button", { name: /Volunteer your agent/ }).count(), 0);
      assert.deepEqual(errors, []);
      console.log(width + "px: queue ordering, pinned public briefs, clipboard, and Status eligibility verified.");
      await context.close();
    }
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
