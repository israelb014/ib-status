// Captures docs/dashboard.png from a running stack.
//   node scripts/screenshot.cjs [dashboard_url] [api_base]
// With docker compose: node scripts/screenshot.cjs http://localhost:8080
// Without a web container, pass the API base and the page is served from web/index.html.
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");

const pageUrl = process.argv[2] || "http://ib-status.local/";
const apiBase = process.argv[3] || "";

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1280, height: 860 }, deviceScaleFactor: 2 });
  if (apiBase) {
    const html = fs.readFileSync(path.join(__dirname, "..", "web", "index.html"), "utf8");
    await page.route("**/*", async (route) => {
      const u = new URL(route.request().url());
      if (u.pathname.startsWith("/api/") || u.pathname === "/metrics") {
        const r = await fetch(apiBase + u.pathname + u.search);
        return route.fulfill({ status: r.status, contentType: "application/json", body: await r.text() });
      }
      return route.fulfill({ status: 200, contentType: "text/html", body: html });
    });
  }
  await page.goto(pageUrl);
  await page.waitForSelector("body[data-loaded=true]", { timeout: 20000 });
  await page.waitForTimeout(500);
  const out = path.join(__dirname, "..", "docs", "dashboard.png");
  await page.screenshot({ path: out, fullPage: true });
  console.log("saved", out);
  await browser.close();
})();
