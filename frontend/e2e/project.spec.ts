import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "@playwright/test";

const apiKey = process.env.P36_API_KEY ?? "";

test.beforeEach(async ({ page }) => {
  await page.goto("/");
});

test("an operator replays a halting scenario and sees the evidence", async ({ page }) => {
  expect(apiKey, "P36_API_KEY must be supplied for the running stack").not.toBe("");
  await page.getByLabel("API key").fill(apiKey);
  await page.getByRole("button", { name: "Connect" }).click();
  await expect(page.getByText("Connected as operator")).toBeVisible();
  await page.getByRole("button", { name: /Looping refund agent/ }).click();
  await expect(page.getByText("Halt run").first()).toBeVisible();
  await expect(page.getByRole("img", { name: /Risk score 94\.7 of 100/ })).toBeVisible();
  await expect(page.getByText("Repeated call to lookup_order")).toBeVisible();
  const folder = process.env.P36_SCREENSHOT_DIR || "../docs/screenshots";
  mkdirSync(folder, { recursive: true });
  await page.screenshot({ path: join(folder, "container-risk-halt.png"), fullPage: true });
});

test("the Alerts page opens once connected", async ({ page }) => {
  expect(apiKey, "P36_API_KEY must be supplied for the running stack").not.toBe("");
  await page.getByLabel("API key").fill(apiKey);
  await page.getByRole("button", { name: "Connect" }).click();
  await expect(page.getByText("Connected as operator")).toBeVisible();
  await page.getByRole("button", { name: "Alerts", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Alerts", exact: true })).toBeVisible();
});

test("Check My Understanding grades a full track", async ({ page }) => {
  await page.getByRole("button", { name: "Check My Understanding" }).click();
  await expect(page.getByRole("heading", { name: "Check My Understanding" })).toBeVisible();
  const grade = page.getByRole("button", { name: "Check all 7 answers" });
  await expect(grade).toBeDisabled();
  const questions = page.locator("article.question");
  await expect(questions).toHaveCount(7);
  for (let index = 0; index < 7; index += 1) {
    await questions.nth(index).getByRole("button").first().click();
  }
  await expect(grade).toBeEnabled();
  await grade.click();
  await expect(page.getByRole("status")).toContainText("/ 7 correct");
});

test("the API Explorer lists operations from the live spec", async ({ page }) => {
  await page.getByRole("button", { name: "API Explorer" }).click();
  await expect(page.getByText("/api/v1/runs/{run_id}/events").first()).toBeVisible();
});
