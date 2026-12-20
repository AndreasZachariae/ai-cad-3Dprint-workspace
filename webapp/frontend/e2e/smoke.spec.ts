// Smoke test (spec §15): open a project, the viewer renders, add a requirement, a failed
// build is shown without breaking the page.
import { expect, test } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

const project = path.join(process.env.CAD_SMOKE_DIR ?? "", "mounting-plate");
const text = "Smoke test: the plate must fit a 100 mm wide shelf";

test("open a project, the viewer renders, add a requirement", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));

  await page.goto("/");
  await page.getByRole("navigation", { name: "Projects" }).getByText("mounting-plate", { exact: true }).click();

  // The viewer draws the built model: a WebGL canvas and the bbox overlay from report.json.
  await expect(page.getByTestId("cad-viewer").locator("canvas").first()).toBeVisible({ timeout: 30_000 });
  await expect(page.getByTestId("bbox-overlay")).toContainText("mm");

  await page.getByRole("button", { name: "Add requirement" }).click();
  await page.getByLabel("Requirement text").fill(text);
  await page.locator("form").getByRole("button", { name: "Add", exact: true }).click();
  await expect(page.getByText(text, { exact: true })).toBeVisible();

  // The files on disk are the state (D-036): project.yaml, requirements.md and a request.
  expect(fs.readFileSync(path.join(project, "project.yaml"), "utf8")).toContain(text);
  expect(fs.readFileSync(path.join(project, "requirements.md"), "utf8")).toContain(text);
  const requests = fs.readdirSync(path.join(project, "requests")).filter((f) => f.endsWith(".md"));
  expect(requests).toHaveLength(1);
  expect(fs.readFileSync(path.join(project, "requests", requests[0]), "utf8")).toMatch(/^status: "?pending"?$/m);

  // A failed build shows its error and keeps the page alive. report.json stores the error as
  // an object; rendering it as text once blanked the whole page (React error #31, D-050).
  const model = path.join(project, "model.py");
  const good = fs.readFileSync(model, "utf8");
  fs.writeFileSync(model, good + "\ndef broken(:\n");
  try {
    await page.getByRole("button", { name: "Rebuild" }).first().click();
    await expect(page.getByTestId("build-error")).toContainText("SyntaxError", { timeout: 30_000 });
    await expect(page.getByTestId("ui-error")).toHaveCount(0);
    await expect(page.getByRole("navigation", { name: "Projects" })).toBeVisible();
  } finally {
    fs.writeFileSync(model, good);
  }

  expect(errors).toEqual([]);
});
