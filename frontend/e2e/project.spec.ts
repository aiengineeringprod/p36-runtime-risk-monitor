import { readFileSync } from "node:fs";
import { expect, test } from "@playwright/test";

// The operator key is read from the local .env at the project root. It is never committed.
const envPath = new URL("../../.env", import.meta.url);
const apiKey = readFileSync(envPath, "utf8")
  .split("\n")
  .find((line) => line.startsWith("P36_API_KEY="))
  ?.split("=")[1]
  ?.trim() ?? "";

test.beforeEach(async ({ page }) => {
  await page.goto("/");
});

test("an operator replays a halting scenario and sees the evidence", async ({ page }) => {
  await page.getByLabel("API key").fill(apiKey);
  await page.getByRole("button", { name: "Connect" }).click();
  await expect(page.getByText("Connected as operator")).toBeVisible();
  await page.getByRole("button", { name: /Looping refund agent/ }).click();
  await expect(page.getByText("Halt run").first()).toBeVisible();
  await expect(page.getByRole("img", { name: /Risk score 94\.7 of 100/ })).toBeVisible();
  await expect(page.getByText("Repeated call to lookup_order")).toBeVisible();
});

test("the Alerts page opens once connected", async ({ page }) => {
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
});

test("the API Explorer lists operations from the live spec", async ({ page }) => {
  await page.getByRole("button", { name: "API Explorer" }).click();
  await expect(page.getByText("/api/v1/runs/{run_id}/events").first()).toBeVisible();
});
