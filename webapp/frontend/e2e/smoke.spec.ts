// Smoke test (spec §15): open a project, the viewer renders with its dimension lines (ticked
// per row, D-057), add a requirement, save a change with a photo through the change dialog
// (no Claude run: that would use the plan's usage limits), a failed build is shown without breaking the page.
import { expect, test } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";

const project = path.join(process.env.CAD_SMOKE_DIR ?? "", "mounting-plate");
const text = "Smoke test: the plate must fit a 100 mm wide shelf";
// A 1×1 PNG, a stand-in for a photo.
const PNG = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==",
  "base64",
);

test("open a project, the viewer renders, add a requirement", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));

  await page.goto("/");
  await page.getByRole("navigation", { name: "Projects" }).getByText("mounting-plate", { exact: true }).click();

  // The viewer draws the built model: a WebGL canvas and the bbox overlay from report.json.
  await expect(page.getByTestId("cad-viewer").locator("canvas").first()).toBeVisible({ timeout: 30_000 });
  await expect(page.getByTestId("bbox-overlay")).toContainText("mm");

  // Dimension lines with parameter names (D-052); hovering a parameter highlights its line.
  const dims = page.getByTestId("dim-overlay");
  await expect(dims).toContainText("length = 80");

  // The labels move in the same task as the viewer's paint (D-057): a camera drag has
  // already moved them when the event handlers return, so they never trail the model.
  const canvas = (await page.getByTestId("cad-viewer").locator("canvas").first().boundingBox())!;
  const moved = await page.evaluate(([x, y]) => {
    const label = document.querySelector<HTMLElement>('[data-testid="dim-overlay"] [aria-label="length = 80"]')!;
    const target = document.elementFromPoint(x, y)!;
    const at = () => `${label.style.left},${label.style.top}`;
    const before = at();
    const opts = { bubbles: true, clientX: x, clientY: y, pointerId: 1, button: 0, buttons: 1, pointerType: "mouse" };
    target.dispatchEvent(new PointerEvent("pointerdown", opts));
    for (let i = 1; i <= 5; i++) target.dispatchEvent(new PointerEvent("pointermove", { ...opts, clientX: x + 30 * i, clientY: y + 10 * i }));
    const after = at(); // no await in between: same task
    target.dispatchEvent(new PointerEvent("pointerup", { ...opts, buttons: 0 }));
    return before !== after;
  }, [canvas.x + canvas.width / 2, canvas.y + canvas.height / 2]);
  expect(moved).toBe(true);
  await page.locator('[data-param="thickness"]').hover();
  await expect(dims.getByRole("button", { name: "thickness = 5" })).toHaveClass(/border-orange-500/);

  // Tick boxes (D-057): parameter lines and measured lines that check a requirement (here R2)
  // are on by default; unticking hides a line, ticking shows it again.
  await expect(dims.getByRole("button", { name: "hole_spacing_x 64" })).toBeVisible();
  await page.getByTestId("measured-dims").getByRole("button", { name: /Measured dimensions/ }).click();
  await page.getByLabel("Show the dimension line of hole_spacing_x").uncheck();
  await page.getByRole("heading", { level: 1 }).hover(); // the hovered row would show it
  await expect(dims.getByRole("button", { name: "hole_spacing_x 64" })).toHaveCount(0);
  await page.getByLabel("Show the dimension line of hole_spacing_x").check();
  await expect(dims.getByRole("button", { name: "hole_spacing_x 64" })).toBeVisible();
  await page.getByLabel("Show the dimension line of thickness").uncheck();
  await page.getByRole("heading", { level: 1 }).hover(); // nothing hovered
  await expect(dims.getByRole("button", { name: "thickness = 5" })).toHaveCount(0);
  await expect(dims.getByRole("button", { name: "length = 80" })).toBeVisible();

  await page.getByRole("button", { name: "Add requirement" }).click();
  await page.getByLabel("Requirement text").fill(text);
  await page.locator("form").getByRole("button", { name: "Add", exact: true }).click();
  // The editor closes once saved (its textarea contains the text too), then the row shows it.
  await expect(page.getByLabel("Requirement text")).toHaveCount(0);
  await expect(page.getByText(text, { exact: true })).toBeVisible();

  // The files on disk are the state (D-036): project.yaml, requirements.md and a request.
  expect(fs.readFileSync(path.join(project, "project.yaml"), "utf8")).toContain(text);
  expect(fs.readFileSync(path.join(project, "requirements.md"), "utf8")).toContain(text);
  const requests = fs.readdirSync(path.join(project, "requests")).filter((f) => f.endsWith(".md"));
  expect(requests).toHaveLength(1);
  expect(fs.readFileSync(path.join(project, "requests", requests[0]), "utf8")).toMatch(/^status: "?pending"?$/m);

  // The change dialog (D-054): long text, a photo, model and effort shown; saved as a request.
  // The panel says which model and effort the next run uses (D-059).
  await expect(page.getByTestId("claude-next")).toContainText("Opus 5.6");
  await page.getByRole("button", { name: /Apply changes with Claude/ }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByTestId("claude-options")).toContainText("recommended");
  await expect(dialog.getByTestId("claude-billing")).toContainText(/usage limits|API/); // what a run is charged to (D-058)
  await expect(dialog.getByLabel("Model")).toHaveValue("opus");
  await expect(dialog.getByTestId("claude-choice")).toContainText("claude-opus-5-6");
  const change = "Make the plate 10 mm wider\n\nThe shelf is wider than I measured, see the photo.";
  await dialog.getByLabel("What should change?").fill(change);
  await dialog.locator('input[type="file"]').setInputFiles({ name: "shelf.png", mimeType: "image/png", buffer: PNG });
  await expect(dialog.getByAltText("shelf.png")).toBeVisible();
  await expect(dialog.getByLabel("Effort")).toHaveValue("high"); // a photo: the larger preset
  await dialog.getByRole("button", { name: "Save as request" }).click();
  await expect(dialog).toHaveCount(0);
  await expect(page.getByRole("listitem").filter({ hasText: "Make the plate 10 mm wider" })).toBeVisible();
  const saved = fs.readdirSync(path.join(project, "requests")).filter((f) => f.includes("wider"));
  expect(saved).toHaveLength(1);
  const body = fs.readFileSync(path.join(project, "requests", saved[0]), "utf8");
  expect(body).toContain("see the photo");
  expect(body).toContain("input/images/shelf.png");
  expect(fs.existsSync(path.join(project, "input", "images", "shelf.png"))).toBe(true);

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
