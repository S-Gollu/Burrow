import { test, expect } from "@playwright/test";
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
  await page.getByRole("button", { name: "Reset map" }).click();
  await expect(page.locator('.react-flow__node[data-id="gold"]')).toHaveCount(
    0,
  );
  expect(requests).toEqual([]);
});
