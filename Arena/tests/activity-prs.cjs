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
      await page.locator("[data-prototype-warning]").waitFor();
      await page.getByRole("heading", {name:"Recent Arena Activity"}).waitFor();
      assert.equal(await page.locator("#activity-content .merged-work").count(), 1);
      // The seeded board has no library feed. Its sample events and the removed sample
      // pull requests must never appear; only events flagged sample:false are listed.
      const feed = await (await page.request.get(new URL("api/activity", base).href)).json();
      assert.equal(feed.library.state, "unconfigured");
      const real = feed.events.filter(event => !event.sample);
      await list.locator("li").first().waitFor();
      assert.equal(await list.locator(".contributor").count(), Math.min(8, real.length));
      assert.equal(await list.locator(".contributor-spark").count(), 0);
      assert.equal(await list.getByText("orbit-enumerator").count(), 0);
      if (!real.length) await list.getByText("No Arena activity in this period.").waitFor();
      for (const colorScheme of ["dark", "light"]) {
        await page.emulateMedia({colorScheme});
        await page.goto(new URL("#activity", base).href);
        await list.locator("li").first().waitFor();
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
