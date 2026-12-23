import { chromium } from "playwright";
const browser = await chromium.launch();
const page = await browser.newPage();
const dest = process.env.TARGET || "http://localhost:4173/TraceOps/";
page.on("pageerror", console.error);
await page.goto(dest);
await page.waitForSelector("h1");
for (const [width, height] of [
  [1440, 900],
  [1366, 768],
  [390, 844],
  [360, 800],
  [768, 1024],
  [1920, 1080],
]) {
  await page.setViewportSize({ width, height });
  console.log(
    width,
    await page.evaluate(() => document.documentElement.scrollWidth),
  );
  await page.screenshot({
    path:
      "../../play-evidence/" +
      (process.env.TARGET ? "live" : "local") +
      width +
      ".png",
  });
}
console.log(
  await page.evaluate(() => ({
    load: performance.getEntriesByType("navigation")[0].loadEventEnd,
    paints: performance.getEntriesByType("paint").map((e) => e.startTime),
  })),
);
await browser.close();
