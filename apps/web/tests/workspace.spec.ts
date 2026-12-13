import { test, expect } from "@playwright/test";
import { readFileSync } from "node:fs";
import type { Graph } from "../src/types";

const guide: Graph = JSON.parse(
  readFileSync(new URL("../src/field-guide.json", import.meta.url), "utf8"),
);

test("rerank local WikiQA examples", async ({ page }) => {
  test.skip(
    process.env.BURROW_TEST_WIKIQA !== "1",
    "Requires a trained local WikiQA workspace",
  );
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/?view=rankers");
  const questions = page.getByLabel("Benchmark question");
  await expect(questions.locator("option")).toHaveCount(237);
  await page.getByLabel("Burrow misses only").check();
  await expect(
    page
      .getByRole("region", { name: "Burrow ranking" })
      .getByRole("button")
      .first()
      .getByLabel("Useful"),
  ).toHaveCount(0);
  await page.getByRole("button", { name: "Edit question" }).click();
  await page
    .getByLabel("Try a different question")
    .fill("When did this happen?");
  await page.getByRole("button", { name: "Rerank" }).click();
  await expect(page.getByRole("status")).toContainText("Unlabeled results", {
    timeout: 15000,
  });
  await expect(page.getByLabel("Useful", { exact: true })).toHaveCount(0);
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
});

test("inspect held-out rankings and Webb evidence on a narrow screen", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByRole("link", { name: /Compare branch rankers/ }).click();
  await expect(
    page.getByRole("table", { name: "Evaluation results" }),
  ).toContainText("MiniLM");
  await expect(page.getByRole("table")).toContainText("Prior model");
  await expect(page.getByRole("table")).toContainText("/ 237");
  await page.getByRole("button", { name: "Synthetic" }).click();
  const questions = page.getByLabel("Benchmark question").locator("option");
  await expect(questions).toHaveCount(20);
  await page.getByRole("button", { name: "Show all 6" }).click();
  const rankings = page.getByRole("region", { name: "Burrow ranking" });
  await expect(rankings.getByRole("button")).toHaveCount(6);
  await rankings.getByRole("button", { name: /Elastic rebound/ }).click();
  await expect(page.getByRole("article")).toContainText("Stored strain");
  await page.getByLabel("Burrow misses only").check();
  await expect(
    rankings.getByRole("button").first().getByLabel("Useful"),
  ).toHaveCount(0);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByText("Training and metrics").click();
  const epoch = page.getByRole("slider", { name: "Inspect epoch" });
  await epoch.press("Home");
  await expect(
    page.getByText("Loss at epoch 1", { exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: /Best validation loss/ }).click();
  await expect(epoch).not.toHaveValue("1");
  await page.getByRole("button", { name: "Webb passages" }).click();
  await expect(questions).toHaveCount(8);
  await expect(page.getByRole("link", { name: /NASA/ })).toHaveAttribute(
    "href",
    /^https:\/\/science\.nasa\.gov\//,
  );
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
});

test("research, expand, inspect evidence, reopen and revoke a shared map", async ({
  page,
  browser,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("/");
  await expect(
    page.getByRole("heading", { name: "Dig into a question." }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "The Webb observatory" }),
  ).toHaveCount(0);
  await page.getByRole("button", { name: "Ready to burrow?" }).click();
  const prompt = page.getByLabel("Topic or research question");
  await expect(prompt).toBeFocused();
  await prompt.fill("Webb");
  await page.getByRole("button", { name: "Research topic" }).click();
  await expect(page.getByText("Saved to Past holes")).toBeVisible();
  await page.locator('.react-flow__node[data-id="mirrors"]').click();
  await expect(
    page.getByRole("heading", { name: "Segmented mirror" }),
  ).toBeVisible();
  await page.getByRole("button", { name: /Evidence 1/ }).click();
  await expect(page.locator("blockquote")).toContainText(
    "18 hexagonal segments",
  );
  await page.getByRole("button", { name: "Expand concept" }).click();
  await expect(page.getByText("8 concepts", { exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByText("8 concepts", { exact: true })).toBeVisible();
  await page.getByRole("link", { name: "Burrow home" }).click();
  await expect(
    page.getByRole("heading", { name: "Dig into a question." }),
  ).toBeVisible();
  await page.getByRole("button", { name: "New burrow", exact: true }).click();
  await expect(prompt).toBeFocused();
  await page.getByRole("button", { name: "Close dialog" }).click();
  await page.getByRole("button", { name: "Past holes", exact: true }).click();
  await page.getByRole("button", { name: /The Webb observatory/ }).click();
  await page.getByRole("button", { name: "Share map" }).click();
  await page.getByRole("button", { name: "Create link" }).click();
  const url = await page.getByLabel("Read-only link").inputValue();
  const other = await browser.newContext();
  const reader = await other.newPage();
  await reader.goto(url);
  await expect(
    reader.getByRole("heading", { name: "The Webb observatory" }),
  ).toBeVisible();
  await expect(
    reader.getByRole("button", { name: "Expand concept" }),
  ).toHaveCount(0);
  await page.getByRole("button", { name: "Revoke link" }).click();
  await expect(page.getByRole("button", { name: "Create link" })).toBeVisible();
  await reader.reload();
  await expect(reader.getByRole("alert")).toContainText("not found");
  await other.close();
  expect(errors).toEqual([]);
});
test("mobile map and accessible list", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await expect(
    page.getByRole("button", { name: "Ready to burrow?" }),
  ).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
  await page.goto("/demo");
  const mirror = page.locator('.react-flow__node[data-id="mirrors"]');
  await expect
    .poll(async () => (await mirror.boundingBox())?.height ?? 0)
    .toBeGreaterThan(40);
  await page.getByRole("button", { name: "List", exact: true }).click();
  await page
    .locator(".concept-list")
    .getByRole("button", { name: /L2 orbit/ })
    .click();
  await expect(page.getByRole("heading", { name: "L2 orbit" })).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
});

test("bundled demo expands and resets without an API", async ({ page }) => {
  const requests: string[] = [];
  await page.route("**/api/**", async (route) => {
    requests.push(route.request().url());
    await route.abort();
  });
  await page.goto("/demo");
  await expect(page.getByRole("button", { name: "Reset map" })).toBeVisible();
  await page.locator('.react-flow__node[data-id="mirrors"]').click();
  await page.getByRole("button", { name: /Evidence 1/ }).click();
  await expect(page.locator("blockquote")).toContainText(
    "18 hexagonal segments",
  );
  await page.getByRole("button", { name: "Expand concept" }).click();
  await expect(page.getByText("8 concepts", { exact: true })).toBeVisible();
  const mirror = page.locator('.react-flow__node[data-id="mirrors"]');
  const gold = page.locator('.react-flow__node[data-id="gold"]');
  const beryllium = page.locator('.react-flow__node[data-id="beryllium"]');
  await expect(page.locator(".react-flow__edge.active-branch")).toHaveCount(3);
  const branchBounds = await Promise.all(
    [mirror, gold, beryllium].map((node) => node.boundingBox()),
  );
  const [parent, firstChild, secondChild] = branchBounds;
  expect(firstChild!.x).toBeGreaterThan(parent!.x + parent!.width);
  expect(firstChild!.x).toBeCloseTo(secondChild!.x, 0);
  expect(firstChild!.y + firstChild!.height).toBeLessThan(secondChild!.y);
  await page.getByRole("button", { name: "Reset map" }).click();
  await expect(page.locator('.react-flow__node[data-id="gold"]')).toHaveCount(
    0,
  );
  expect(requests).toEqual([]);
  await page.getByRole("link", { name: "Burrow home" }).click();
  await expect(
    page.getByRole("link", { name: /Compare branch rankers/ }),
  ).toBeVisible();
});

test("cross-links stay available in the inspector", async ({ page }) => {
  const id = "85c9e0ec-4468-46dd-a496-2bdb837c3516";
  await page.route("**/api/shared/" + id, (route) =>
    route.fulfill({
      json: {
        id,
        graph: {
          ...guide,
          edges: [
            ...guide.edges,
            { source: "mirrors", target: "orbit", relation: "See also" },
            { source: "nircam", target: "gold", relation: "See also" },
          ],
        },
      },
    }),
  );
  await page.goto("/#share/" + id + "/" + "a".repeat(32));
  await expect(page.locator(".react-flow__edge")).toHaveCount(
    guide.edges.length,
  );
  await expect
    .poll(() =>
      page.locator(".canvas").evaluate((canvas) => {
        const frame = canvas.getBoundingClientRect();
        const root = canvas
          .querySelector(".map-concept.root")!
          .getBoundingClientRect();
        return root.left > frame.left && root.right < frame.right;
      }),
    )
    .toBe(true);
  await page.locator('.react-flow__node[data-id="mirrors"]').press("Enter");
  const notes = page.getByRole("complementary", { name: "Concept inspector" });
  await notes.getByRole("button", { name: "L2 orbit" }).click();
  await expect(notes.getByRole("heading", { name: "L2 orbit" })).toBeVisible();
});
