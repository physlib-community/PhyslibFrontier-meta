// Run against a running, populated Arena. Usage: node Arena/tests/page-layout.cjs URL [ticket-id]
// Requires Playwright with Chrome installed. Set PLAYWRIGHT_CHANNEL=chromium for bundled Chromium.
const assert = require("node:assert/strict");
const { chromium } = require("playwright");

async function titleStyle(page, title) {
  const heading = page.getByRole("heading", { level: 1, name: title, exact: true });
  await heading.waitFor();
  return heading.evaluate(async (element) => {
    await document.fonts.ready;
    await new Promise(requestAnimationFrame);
    const style = getComputedStyle(element);
    const box = element.getBoundingClientRect();
    const header = document.querySelector(".arena-header").getBoundingClientRect();
    if (box.top < header.bottom - 1 || box.bottom > innerHeight) {
      throw new Error(element.textContent + " is outside the visible area below the header");
    }
    return {
      family: style.fontFamily,
      size: style.fontSize,
      weight: style.fontWeight,
      spacing: style.letterSpacing,
      lineHeight: style.lineHeight,
      topGap: box.top - header.bottom,
      scroll: window.scrollY,
      geistLoaded: [...document.fonts].some(font => font.family === "Geist" && font.status === "loaded"),
    };
  });
}

async function checkTicket(page, base, id, wide) {
  await page.goto(new URL("#roadmap/" + encodeURIComponent(id), base).href);
  const article = page.locator("#goal-reading article");
  const discussion = article.getByRole("heading", { level: 2, name: "Discussion", exact: true });
  await discussion.waitFor();
  const positions = await article.evaluate(element => {
    const rect = selector => element.querySelector(selector).getBoundingClientRect();
    const article = element.getBoundingClientRect();
    const back = rect("[data-back-to-goals]");
    const history = rect(".ticket-history-link");
    const title = rect("h1");
    const nav = document.querySelector(".ticket-sidebar").getBoundingClientRect();
    return {
      backLeft: Math.abs(back.left - article.left),
      historyRight: Math.abs(history.right - article.right),
      aboveTitle: Math.max(back.bottom, history.bottom) <= title.top,
      navLeft: nav.right <= article.left,
      navAbove: nav.bottom <= article.top,
    };
  });
  assert(positions.backLeft < 2 && positions.historyRight < 2 && positions.aboveTitle,
    "Back to Goals and View History should align to the article edges above its title");
  assert(wide ? positions.navLeft : positions.navAbove, "Ticket navigation overlaps the article");

  assert(await article.locator(".reader-prompt").evaluate(element => {
    const s = getComputedStyle(element);
    const token = document.createElement("span");
    token.style.background = "var(--surface-secondary)";
    element.append(token);
    const expected = getComputedStyle(token).backgroundColor;
    token.remove();
    return s.backgroundColor === expected && expected !== getComputedStyle(document.body).backgroundColor
      && s.borderTopLeftRadius === "0px" && s.borderTopRightRadius === "0px"
      && s.borderBottomLeftRadius === "0px" && s.borderBottomRightRadius === "0px";
  }), "The prompt needs a filled, square-cornered panel");
  assert(await discussion.evaluate(heading => {
    const section = heading.closest(".goal-details");
    const style = getComputedStyle(section);
    const roadmap = section.parentElement.querySelector(".reader-roadmap");
    return section === section.parentElement.lastElementChild
      && roadmap.getBoundingClientRect().bottom <= section.getBoundingClientRect().top
      && parseFloat(style.marginTop) >= 24 && parseFloat(style.paddingTop) >= 16
      && parseFloat(style.borderTopWidth) > 0;
  }), "Discussion needs a visible section break at the bottom of the roadmap");

  await page.getByRole("navigation", { name: "Ticket sections" }).getByRole("link", { name: "Discussion" }).click();
  await page.waitForFunction(() => document.activeElement?.textContent === "Discussion");
  assert.equal(new URL(page.url()).hash, "#roadmap/" + encodeURIComponent(id) + "/discussion");
  assert(await article.getByRole("heading", { level: 2, name: "Roadmap", exact: true }).isVisible());
}

async function checkLayout(browser, base, ticket, width, theme) {
  const page = await browser.newPage({ viewport: { width, height: 900 } });
  try {
    await page.goto(base.href);
    const splash = page.locator("#arena-splash");
    await splash.getByRole("heading", { name: "Let’s formalize physics." }).waitFor();
    assert.equal(await splash.locator('a[href*="preview-null-cone"]').count(), 0,
      "The rejected cone ticket illustration returned to the splash");
    if (theme === "dark") await page.getByRole("button", { name: "Switch to dark mode" }).click();
    assert.equal(await page.locator("html").getAttribute("data-theme"), theme);
    await splash.getByRole("link", { name: "Enter the Arena" }).click();
    const goals = await titleStyle(page, "Goals");
    assert.equal(goals.scroll, 0, "Entering Goals should start at the page top");
    const navigation = page.getByRole("navigation", { name: "Arena", exact: true });
    await navigation.getByRole("link", { name: "Activity" }).click();
    const activity = await titleStyle(page, "Activity");
    await navigation.getByRole("link", { name: "About" }).click();
    const about = await titleStyle(page, "About Physlib Arena");
    assert(about.geistLoaded && about.family.startsWith("Geist") && about.weight === "500");
    assert.deepEqual(goals, about, "Goals heading differs from About");
    assert.deepEqual(activity, about, "Activity heading differs from About");
    await page.evaluate(() => window.scrollTo(0, 300));
    await navigation.getByRole("link", { name: "Goals" }).click();
    assert.deepEqual(await titleStyle(page, "Goals"), goals, "Goals navigation should return to its heading");
    await page.reload();
    assert.deepEqual(await titleStyle(page, "Goals"), goals, "A direct Goals visit should start at its heading");
    const card = page.locator("#goal-" + ticket);
    const summary = card.locator(".goal-summary");
    const summaryInset = () => summary.evaluate(element =>
      element.getBoundingClientRect().top - element.closest(".goal").getBoundingClientRect().top);
    const collapsedInset = await summaryInset();
    await card.locator(".goal-title").click();
    assert.equal(await summaryInset(), collapsedInset, "Opening a ticket should keep its description in place");
    assert.equal(await summary.evaluate(element => getComputedStyle(element).webkitLineClamp), "none",
      "Opening a ticket should reveal its full description");
    await checkTicket(page, base, ticket, width >= 768);
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), "Horizontal page overflow");
    console.log(width + "px " + theme + ": titles (" + about.size + " Geist " + about.weight
      + "), splash, article navigation, prompt and discussion verified");
  } finally {
    await page.close();
  }
}

async function main() {
  const base = new URL(process.argv[2] || "http://127.0.0.1:8877/");
  if (!base.pathname.endsWith("/")) base.pathname += "/";
  const browser = await chromium.launch({ channel: process.env.PLAYWRIGHT_CHANNEL || "chrome" });
  try {
    let ticket = process.argv[3];
    if (!ticket) {
      const response = await fetch(new URL("api/board", base));
      assert(response.ok, "Arena board request failed: " + response.status);
      const board = await response.json();
      ticket = board.goals.find(goal => goal.roadmap && !goal.deleted)?.id;
      assert(ticket, "Supply the id of a ticket with a roadmap or load the worked tickets first");
    }
    for (const width of [1440, 390]) {
      for (const theme of ["light", "dark"]) await checkLayout(browser, base, ticket, width, theme);
    }
  } finally {
    await browser.close();
  }
}

main().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
