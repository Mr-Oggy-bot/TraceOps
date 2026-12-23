import { test, expect } from "@playwright/test";
test.beforeEach(async ({ page }) => {
  page.on("pageerror", (e) => {
    throw e;
  });
  await page.goto("./");
  await expect(page.locator("h1")).toBeVisible();
});
test("service and severity reconcile and search narrows rows", async ({
  page: p,
}) => {
  await expect(p.locator(".row")).toHaveCount(12);
  await p.locator(".bars").first().click();
  await expect(p.locator(".row")).toHaveCount(6);
  await p.selectOption("[aria-label=Severity]", "ERROR");
  await expect(p.locator(".row")).toHaveCount(3);
  await p.fill("input", "completed");
  await expect(p.locator(".row")).toHaveCount(0);
  await p.getByText(/No matches/).click();
  await expect(p.locator(".row")).toHaveCount(12);
});
test("timeline, keyboard, shareable observation, exact highlight", async ({
  page: p,
}) => {
  await p.locator(".tick").first().focus();
  await p.keyboard.press("Enter");
  await expect(p.locator("dialog")).toContainText("SHA-256");
  await p.keyboard.press("Escape");
  await expect(p.locator("dialog")).not.toBeVisible();
  await p.getByRole("button", { name: "Report", exact: true }).click();
  await p.locator("main .quote").first().click();
  await expect(p.locator("mark")).toHaveText(
    "handler failure in new checkout path",
  );
  await p.reload();
  await expect(p.locator("mark")).toBeVisible();
  await p.getByText("Back to report").click();
  const dl = p.waitForEvent("download");
  await p.locator("main a[download]").click();
  expect((await dl).suggestedFilename()).toBe("done.md");
});
test("replay, pause, resume and skip", async ({ page: p }) => {
  await p.getByText("Investigate incident").click();
  const box = p.locator("#replay");
  await box.getByText("Pause").click();
  await box.getByText("Next").click();
  await expect(box).toContainText("Deployment context");
  await box.getByText("Back").click();
  await box.locator("select").selectOption("2");
  await box.getByText("Resume").click();
  await expect(box).toContainText("Deployment context");
  await box.getByText("Restart").click();
  await box.getByText("Skip to report").click();
  await expect(p.locator("main .quote")).toHaveCount(2);
});
test("challenge and empty incident isolation", async ({ page: p }) => {
  await p.getByText("Causality challenge").click();
  await p.locator(".choice").first().click();
  await expect(p.locator("main")).toContainText("partial failure");
  await p.locator(".choice").last().click();
  await expect(p.locator("main")).toContainText("Exactly");
  await p.getByText("Missing logs", { exact: false }).first().click();
  await expect(p.locator("h1")).toContainText("quiet");
  await expect(p.locator(".row,.tick,main .quote")).toHaveCount(0);
  await p.locator(".dep").click();
  await expect(p.locator("dialog")).toContainText("r28");
  await p.keyboard.press("Escape");
  await p.getByText("View report →").click();
  await expect(p.locator("main article")).toContainText("0 incident logs");
  await expect(p.locator("main a[download]")).toHaveAttribute(
    "href",
    "/TraceOps/inconclusive.md",
  );
  await p.getByText("Compare", { exact: true }).click();
  await expect(p.locator(".compare")).toContainText("INCONCLUSIVE");
});
test("mobile and tablet layout and inert links", async ({ page: p }) => {
  for (const width of [360, 390, 768, 1366, 1440, 1920]) {
    await p.setViewportSize({ width, height: 800 });
    expect(await p.evaluate(() => document.documentElement.scrollWidth)).toBe(
      width,
    );
  }
  await p.setViewportSize({ width: 360, height: 800 });
  await p.getByText("Explore evidence").click();
  await p.locator(".row").first().click();
  await p.locator("summary").click();
  await expect(p.locator("details pre")).toBeVisible();
  await p.keyboard.press("Escape");
  await p.getByText("Build TraceOps with me").click();
  await expect(p.locator(".issue")).toHaveCount(5);
});

test("static assets, downloads and non-interactive replay completion", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("console", (msg) => {
    if (msg.type() === "error") errors.push(msg.text());
  });
  page.on("requestfailed", (req) => errors.push(req.url()));
  await page.reload();
  await page.getByText("Investigate incident").click();
  await page.locator("#replay select").selectOption("2");
  await expect(page.locator("#replay")).toContainText("Final report", {
    timeout: 15000,
  });
  await expect(page.locator("main article")).toBeVisible();
  expect(errors).toEqual([]);
  for (const name of ["done", "inconclusive"]) {
    const response = await page.request.get("./" + name + ".md");
    expect(response.ok()).toBeTruthy();
    expect(await response.text()).toContain("TraceOps investigation report");
  }
});
