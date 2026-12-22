import { defineConfig } from "@playwright/test";
const url = "http://127.0.0.1:8731";
export default defineConfig({
  testDir: "e2e",
  workers: 1,
  timeout: 45000,
  expect: { timeout: 9000 },
  use: {
    actionTimeout: 8000,
    baseURL: url,
    channel: process.env.BROWSER_CHANNEL || "msedge",
    viewport: { width: 1366, height: 768 },
  },
  webServer: ["", "--manual"].map((flag, i) => ({
    cwd: "..",
    command: "python -X utf8 tests/browser_server.py " + flag,
    url: "http://127.0.0.1:" + (8731 + i) + "/readyz",
    timeout: 60000,
  })),
});
