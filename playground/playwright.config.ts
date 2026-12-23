import { defineConfig } from "@playwright/test";
export default defineConfig({
  workers: 1,
  testMatch: "browser.spec.ts",
  use: {
    baseURL: process.env.TARGET || "http://localhost:4173/TraceOps/",
    reducedMotion: "reduce",
  },
  webServer: process.env.TARGET
    ? undefined
    : {
        command: "npm run preview",
        url: "http://localhost:4173/TraceOps/",
        reuseExistingServer: !process.env.CI,
      },
});
