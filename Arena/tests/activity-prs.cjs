const assert = require("node:assert/strict");
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || "playwright");

// Run against a seeded Arena with no configured library. The optional second URL
// is the historical Activity site, used to compare the actual layout in Chrome.
const [base, archive] = process.argv.slice(2);
if (!base) throw new Error("Pass the URL of a worked-example Arena.");

async function geometry(row) {
  return row.evaluate(element => {
    const css = getComputedStyle(element);
    const bounds = selector => element.querySelector(selector).getBoundingClientRect();
    return { height: element.getBoundingClientRect().height, columns: css.gridTemplateColumns.split(" ").length,
      avatar: bounds("img, .sample-avatar").height, badge: bounds(".contributor-kind").height,
      spark: bounds(".contributor-spark").height, titleInOwnRow: bounds(".contributor-task").top >= bounds(".contributor-name").bottom };
  });
}

(async () => {
  const browser = await chromium.launch({ channel: "chrome" });
  try {
    for (const width of [1440, 390]) {
      const context = await browser.newContext({ viewport: { width, height: 900 } });
      const page = await context.newPage();
      const errors = [];
      page.on("pageerror", err => errors.push(err.message));
      await page.goto(new URL("#activity", base).href);
      const list = page.locator("#globe-contributors");
      const row = list.locator(".contributor").first();
      const warning = page.locator("[data-prototype-warning]");
      await row.waitFor();
      assert.equal(await page.locator("#activity-content .merged-work").count(), 1);
      assert.equal(await page.locator("#frontier-activity-counts").count(), 0);
      await warning.waitFor();
      assert.equal(await page.getByText("Sample pull requests", {exact: true}).count(), 0);
      assert.equal(await list.locator(".contributor").count(), 8);
      assert.equal(await list.locator(".contributor-spark i").count(), 8 * 18);
      assert.equal(await row.locator(".contributor-kind").textContent(), "Merged");
      assert.equal(await list.locator('a[href^="https://github.com/"]').count(), 0);
      const measured = await geometry(row);
      assert.equal(measured.height, width === 1440 ? 46 : 89);
      assert.equal(measured.avatar, 26);
      if (archive) {
        const old = await context.newPage();
        const date = new Date().toISOString();
        const item = {author: "fixture-author", number: 42, title: "Fixture PR", url: "https://github.com/fixture/library/pull/42", date,
                      state: "merged", library: "core", subject: "QuantumInfo", additions: 16 };
        await old.route("**/api/timeline", r => r.fulfill({json:{from:date.slice(0,10), through:date.slice(0,10), checked_at:date, events:[item]}}));
        await old.route("**/api/activity", r => r.fulfill({json:{items:[item], contributor_totals:{"fixture-author":[[date,16]]}}}));
        await old.goto(new URL("#activity", archive).href);
        const oldRow = old.locator("#globe-contributors .contributor").first();
        await oldRow.waitFor();
        assert.deepEqual(measured, await geometry(oldRow));
        await old.close();
      }
      const subject = page.getByRole("combobox", {name:"Physlib Globe subject"});
      await subject.locator('option[value="QuantumInfo"]').waitFor({state:"attached"});
      const wholeGlobe = await subject.inputValue();
      await subject.selectOption("QuantumInfo");
      await page.getByRole("heading", {name:"Recent Contributions · Quantum Info"}).waitFor();
      assert.deepEqual((await list.locator(".contributor-name").allTextContents()).sort(), ["entropy-index", "trace-pencil"]);
      await subject.selectOption(wholeGlobe);
      await page.getByRole("button", {name:"Next page"}).click();
      assert.equal(await list.locator(".contributor").count(), 1);
      await page.getByRole("button", {name:"Previous page"}).click();
      await page.locator("#globe-window").selectOption("7");
      assert.equal(await list.locator(".contributor").count(), 5);
      await page.locator("#globe-date").focus();
      await page.keyboard.press("Home");
      await list.getByText("No pull requests in this period.").waitFor();
      await page.getByRole("button", {name:"Latest", exact:true}).click();
      await row.locator(".contributor-task").click();
      await page.locator("#status-preview-compactification").waitFor();
      assert.equal(new URL(page.url()).hash, "#roadmap/preview-compactification/status");
      for (const colorScheme of ["dark", "light"]) {
        await page.emulateMedia({colorScheme});
        await page.goto(new URL("#activity", base).href);
        await row.waitFor();
        assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      }

      const date = new Date().toISOString();
      const library = {state:"ready", pulls: [{number:33, date, title:"A verified upstream PR", author:"fixture-author",
        state:"open", folders:["QuantumInfo"], additions:14, url:"https://github.com/fixture/frontier/pull/33"}]};
      let sampleData = true;
      await page.route("**/api/activity", r => r.fulfill({
        json:{scope:"frontier", from:date, through:date, events:[], library, sample_data:sampleData}
      }));
      await page.reload();
      await list.getByRole("link", {name:"A verified upstream PR"}).waitFor();
      assert.equal(await row.locator(".contributor-task").getAttribute("href"), library.pulls[0].url);
      assert.equal(await row.locator("img").count(), 1);
      await warning.waitFor();
      library.pulls = [];
      await page.reload();
      await list.getByText("No pull requests in this period.").waitFor();
      await warning.waitFor();
      library.state = "unconfigured";
      await page.reload();
      await row.waitFor();
      assert.equal(await list.locator("a.contributor-task").count(), 0);
      assert.equal(await list.locator("span.contributor-task").count(), 8);
      const noMerges = list.locator(".contributor").filter({has:page.getByText("packet-ledger", {exact:true})});
      assert.equal(await noMerges.locator(".contributor-total").textContent(), "0");
      sampleData = false;
      await page.route("**/api/access", async r => {
        const response = await r.fetch();
        await r.fulfill({ response, json: { ...await response.json(), sample_data:false } });
      });
      await page.reload();
      await list.getByText("No pull requests in this period.").waitFor();
      assert.equal(await list.locator(".contributor").count(), 0);
      assert(await warning.isHidden());
      assert.deepEqual(errors, []);
      await context.close();
      console.log(width + "px PR layout, real/empty/sample sources, dates, pagination and evidence navigation passed.");
    }
  } finally { await browser.close(); }
})().catch(e => { console.error(e); process.exitCode = 1; });
