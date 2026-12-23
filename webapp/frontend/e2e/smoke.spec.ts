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

// Claude's questions (D-061): an open question set opens as a form by itself; a measurement,
// a decision and a text answer are filled in and saved (no Claude run); the file holds them.
test("answer Claude's questions in the question form", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  fs.mkdirSync(path.join(project, "input", "images"), { recursive: true });
  fs.writeFileSync(path.join(project, "input", "images", "socket.png"), PNG);
  // A saved photo measurement (`cad photo --save shelf`, D-063): the set shows its check image.
  const measured = path.join(project, "measurements");
  fs.mkdirSync(measured, { recursive: true });
  fs.writeFileSync(path.join(measured, "shelf.png"), PNG);
  fs.writeFileSync(
    path.join(measured, "shelf.yaml"),
    [
      "name: shelf",
      "photo: input/images/socket.png",
      "created: 2026-12-22T20:55",
      "method: plane 210 × 297 mm (given), perspective removed",
      "values:",
      "- {name: board, mm: 18.4, length: 18.4, unit: mm, ratio: 1.0}",
      "",
    ].join("\n"),
  );
  const folder = path.join(project, "questions");
  fs.mkdirSync(folder, { recursive: true });
  const file = "2026-12-22T2100-plate-mounting-details.yaml";
  fs.writeFileSync(
    path.join(folder, file),
    [
      "status: open",
      "summary: Plate mounting details",
      "intro: The photo shows the shelf; one measurement fixes the hole spacing.",
      "created: '2026-12-22T21:00:00'",
      "measurements: [shelf]",
      "questions:",
      "- id: shelf_depth",
      "  type: measure",
      "  text: Depth of the shelf board",
      "  detail: Calipers at the front edge (red arrow).",
      "  image: input/images/socket.png",
      "  unit: mm",
      "  estimate: 18",
      "  min: 10",
      "  max: 40",
      "  answer:",
      "- id: screws",
      "  type: choice",
      "  text: Which screws do you have?",
      "  options:",
      "  - label: M4 wood screws",
      "    detail: Countersunk holes.",
      "  - label: M3 machine screws",
      "  recommended: M4 wood screws",
      "  answer:",
      "- id: colour",
      "  type: text",
      "  text: Any constraint on the look?",
      "  answer:",
      "",
    ].join("\n"),
  );

  await page.goto("/");
  await page.getByRole("navigation", { name: "Projects" }).getByText("mounting-plate", { exact: true }).click();
  const dialog = page.getByTestId("questions-dialog");
  await expect(dialog).toBeVisible({ timeout: 15_000 }); // opens by itself once
  await expect(dialog).toContainText("one measurement fixes the hole spacing");
  await expect(dialog.getByAltText("Image for: Depth of the shelf board")).toBeVisible();
  const card = page.getByTestId("questions-measurements");
  await expect(card).toContainText("Measured in your photos");
  await expect(card).toContainText("board = 18.4 mm");
  await expect(card).toContainText("how: plane 210 × 297 mm (given), perspective removed");
  await expect(card.getByAltText(/Check image for shelf/)).toBeVisible();
  await expect(page.getByTestId("questions-progress")).toHaveText("0 of 3 answered");

  const depth = page.getByTestId("question-shelf_depth").getByRole("textbox");
  await depth.fill("55");
  await expect(page.getByTestId("question-shelf_depth")).toContainText("Outside the expected 10–40 mm");
  await depth.fill("19,5");
  await expect(page.getByTestId("question-shelf_depth")).not.toContainText("Outside the expected");
  await expect(page.getByTestId("question-screws")).toContainText("recommended");
  await page.getByTestId("question-screws").getByText("M3 machine screws").click();
  await page.getByTestId("question-colour").getByRole("textbox").fill("White, matches the shelf");
  await expect(page.getByTestId("questions-progress")).toHaveText("3 of 3 answered");
  await page.getByRole("button", { name: "Save answers" }).click();
  await expect(dialog).toHaveCount(0);

  const saved = fs.readFileSync(path.join(folder, file), "utf8");
  expect(saved).toMatch(/^status: answered$/m);
  expect(saved).toContain("answer: 19.5");
  expect(saved).toContain("answer: M3 machine screws");
  expect(fs.readFileSync(path.join(project, "requirements.md"), "utf8")).toContain("Depth of the shelf board → 19.5 mm");
  await expect(page.getByText(/Your answers to “Plate mounting details” wait/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Photo measurements (1)" })).toBeVisible();
  await expect(page.getByTestId("measurement-card")).toContainText("board = 18.4 mm");
  expect(errors).toEqual([]);
});

test("the theme switch cycles system, light and dark and is kept", async ({ page }) => {
  // The system scheme is set before each load: a media change emulated on an open page does
  // not always reach the page's listener in headless Chromium.
  await page.emulateMedia({ colorScheme: "dark" });
  await page.goto("/");
  const html = page.locator("html");
  const sw = page.getByTestId("theme-switch");
  await expect(sw).toHaveAttribute("aria-label", "Theme: follows the system (now dark)");
  await expect(html).toHaveClass(/dark/);
  await sw.click(); // → light, although the system is dark
  await expect(html).not.toHaveClass(/dark/);
  await sw.click(); // → dark
  await expect(html).toHaveClass(/dark/);
  await page.emulateMedia({ colorScheme: "light" });
  await page.reload();
  await expect(sw).toHaveAttribute("aria-label", "Theme: dark");
  await expect(html).toHaveClass(/dark/);
  await sw.click(); // → back to the system, now light
  await expect(sw).toHaveAttribute("aria-label", "Theme: follows the system (now light)");
  await expect(html).not.toHaveClass(/dark/);
});
