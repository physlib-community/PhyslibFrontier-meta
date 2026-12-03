const assert = require("node:assert/strict");
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || "playwright");

// Run against a read-only worked-example board, or pass --writable for invitation checks on a writable fixture.
const [base, option] = process.argv.slice(2);
const writable = option === "--writable";
const archive = writable ? undefined : option;
if (!base) throw new Error("Pass the URL of an Arena with the worked tickets.");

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

async function copyAutoHandoff(page, button) {
  const response = page.waitForResponse(reply => new URL(reply.url()).pathname.endsWith("/api/workers/auto-invite"));
  await button.click();
  const invite = await response;
  assert.equal(invite.status(), 201);
  assert.deepEqual(invite.request().postDataJSON(), {});
  const { pairing_code: code } = await invite.json();
  await page.waitForFunction(async token => (await navigator.clipboard.readText()).includes(token), code);
  return page.evaluate(() => navigator.clipboard.readText());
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
      const confirm = panel.getByRole("button", { name: "Volunteer your agent", exact: true });
      const publicSite = new URL(await page.locator('meta[name="arena-url"]').getAttribute("content"));
      await confirm.waitFor();
      await menu.click();
      const options = panel.getByRole("option");
      const titles = await options.allTextContents();
      assert.equal(titles[0], "Pick for me");
      assert(titles.length >= 4, "At least three ranked native tickets should be available.");
      for (let i = 1; i < titles.length; i++) assert(titles[i].startsWith(i + ". "));

      if (writable) {
        await options.first().click();
        const fromActivity = await copyAutoHandoff(page, confirm);
        assert(fromActivity.includes(new URL("api/workers/auto", publicSite).href));
        assert.match(fromActivity, /random number generator/);
        assert.doesNotMatch(fromActivity, /briefs\/[^ ]/);
        await page.goto(new URL("#goals", base).href);
        const auto = page.locator("#agent-queue").getByRole("button", { name: "Pick for me", exact: true });
        const fromGoals = await copyAutoHandoff(page, auto);
        const instruction = text => text.replace(/oracle_pick_[A-Za-z0-9_-]{32}/g, "CODE")
          .replace(/Before \S+, POST/, "Before DEADLINE, POST");
        assert.equal(instruction(fromGoals), instruction(fromActivity));

        await page.goto(new URL("#activity", base).href);
        await menu.click();
        await options.nth(2).click();
        const manual = page.waitForResponse(reply => new URL(reply.url()).pathname.endsWith("/api/workers/invite"));
        await confirm.click();
        const result = await manual;
        assert.equal(result.status(), 201);
        assert.equal(result.request().postDataJSON().goal_id, await panel.locator("select").inputValue());
        const { pairing_code: code } = await result.json();
        await page.waitForFunction(async token => (await navigator.clipboard.readText()).includes(token), code);
        assert.deepEqual(errors, []);
        console.log(width + "px: both automatic handoffs and the manually selected ticket verified.");
        await context.close();
        continue;
      }

      assert(await confirm.isDisabled(), "Read-only Activity should leave automatic claiming unavailable.");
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
      assert.equal(brief.origin, publicSite.origin);
      const board = await page.request.get(new URL("api/board", base).href);
      assert(board.ok());
      const goal = (await board.json()).goals.find(goal => goal.id === id);
      assert(goal, "Activity should copy a brief for a current board ticket.");
      assert.equal(brief.searchParams.get("revision"), String(goal.revision));
      assert.equal(brief.searchParams.get("checkpoint"), checkpoint);
      assert((await page.request.get(new URL(brief.href.slice(publicSite.href.length), base).href)).ok());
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
      await status.waitFor();
      assert.equal(await status.getByRole("button", { name: /Volunteer your agent/ }).count(), 0);
      if (checkpoint) {
        const availableBrief = status.locator(`.checkpoint-row[value="${checkpoint}"]`).getByRole("link", { name: /Checkpoint brief/ });
        assert.equal(await availableBrief.getAttribute("href"), brief.href);
        const blocked = status.locator('.checkpoint-row[data-state="blocked"]');
        assert(await blocked.count(), "The worked roadmap should include a dependent checkpoint.");
        assert.equal(await blocked.getByRole("button", { name: /Volunteer your agent/ }).count(), 0);
      }
      await page.goto(new URL("#goals", base).href);
      assert(await page.locator("#agent-queue").getByRole("button", { name: "Pick for me", exact: true }).isDisabled());
      await page.goto(new URL("#roadmap/preview-null-cone/status", base).href);
      await status.locator("#status-preview-null-cone").waitFor();
      assert.equal(await status.getByRole("button", { name: /Volunteer your agent/ }).count(), 0);
      assert.deepEqual(errors, []);
      console.log(width + "px: queue ordering, pinned public briefs, clipboard, and Status eligibility verified.");
      await context.close();
    }
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
