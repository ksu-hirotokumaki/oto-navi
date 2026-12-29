import { defineConfig } from "@playwright/test";

const { OTONAVI_QA_URL: baseURL, OTONAVI_QA_OUTPUT: outputDir } = process.env;
if (!baseURL || !outputDir) throw new Error("Run qa_agent_mock.py to start the isolated test server");

export default defineConfig({
  testDir: ".",
  testMatch: [
    "agent-mock.spec.mjs", "dlg-01-ab-duration.spec.mjs",
    "search-ac12.spec.mjs", "offline-ac09.spec.mjs", "keyboard-ac08.spec.mjs", "preview-ac03.spec.mjs",
    "license-ac06.spec.mjs", "clarification-ac02.spec.mjs", "manual-search-ac01.spec.mjs",
  ],
  outputDir,
  workers: 1,
  timeout: 30_000,
  use: { baseURL, channel: "chrome", serviceWorkers: "block" },
});
