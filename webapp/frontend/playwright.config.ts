// Playwright smoke test of the web UI (spec §15, M8): `npm run smoke`.
// Serves a built copy of a golden example from a temporary folder (e2e/serve-examples.sh), so
// the test may write requirements without touching examples/ or projects/. Headless Chromium
// renders WebGL with SwiftShader (no GPU in the container or on CI runners).
import { defineConfig } from "@playwright/test";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

// One folder per run; the test workers inherit the variable from the runner process.
process.env.CAD_SMOKE_DIR ??= fs.mkdtempSync(path.join(os.tmpdir(), "cad-smoke-"));
const port = Number(process.env.CAD_SMOKE_PORT ?? 8799);
const baseURL = `http://127.0.0.1:${port}`;

export default defineConfig({
  testDir: "e2e",
  timeout: 90_000,
  workers: 1,
  reporter: [["list"]],
  use: {
    baseURL,
    browserName: "chromium",
    viewport: { width: 1600, height: 950 },
    launchOptions: { args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"] },
    screenshot: "only-on-failure",
  },
  webServer: {
    command: `bash e2e/serve-examples.sh "${process.env.CAD_SMOKE_DIR}" ${port}`,
    url: `${baseURL}/api/health`,
    timeout: 180_000,
    reuseExistingServer: false,
    stdout: "ignore",
    stderr: "pipe",
  },
});
