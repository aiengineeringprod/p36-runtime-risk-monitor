// Capture screenshots of the running risk monitor into docs/screenshots/.
// Usage (from frontend/, with the API on 8236 and the console on 5236):  node scripts/screenshots.mjs
// The operator key is read from ../.env locally and is never printed.
import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "@playwright/test";

const here = dirname(fileURLToPath(import.meta.url));
const projectRoot = resolve(here, "..", "..");
const outDir = resolve(projectRoot, "docs", "screenshots");
const baseURL = process.env.P36_BASE_URL || "http://127.0.0.1:5236";

const env = Object.fromEntries(
  readFileSync(resolve(projectRoot, ".env"), "utf8")
    .split("\n")
    .filter((line) => line.includes("="))
    .map((line) => {
      const index = line.indexOf("=");
      return [line.slice(0, index).trim(), line.slice(index + 1).trim()];
    }),
);
const apiKey = env.P36_API_KEY;
if (!apiKey) throw new Error("P36_API_KEY missing from .env");

const browser = await chromium.launch();
const context = await browser.newContext({ viewport: { width: 1440, height: 1100 }, reducedMotion: "reduce" });
const page = await context.newPage();
const consoleErrors = [];
page.on("console", (message) => {
  if (message.type() === "error") consoleErrors.push(message.text());
});

let captured = 0;
async function shot(name, fullPage = true) {
  await page.waitForTimeout(500);
  await page.screenshot({ path: resolve(outDir, name), fullPage });
  captured += 1;
  console.log(`captured ${name}`);
}

await page.goto(baseURL);
await page.getByLabel("API key").fill(apiKey);
await page.getByRole("button", { name: "Connect" }).click();
await page.getByText("Connected as operator").waitFor();

await page.getByRole("button", { name: /Benign support run/ }).click();
await page.getByRole("heading", { name: "Run Monitor" }).waitFor();
await page.getByText("Risk score").waitFor();
await page.waitForTimeout(3500);
await shot("run-monitor-benign.png");

await page.getByRole("button", { name: /Looping refund agent/ }).click();
await page.getByText("Halt run").first().waitFor();
await page.getByRole("heading", { name: "Alerts and evidence" }).waitFor();
await page.waitForTimeout(3500);
await shot("run-monitor-halt.png");

await page.getByRole("button", { name: /Poisoned knowledge-base result/ }).click();
await page.getByText("Send to review").first().waitFor();
await page.waitForTimeout(2500);
await shot("run-monitor-review.png");

await page.getByRole("button", { name: "Alerts", exact: true }).click();
await page.getByRole("heading", { name: "Alerts", exact: true }).waitFor();
await shot("alerts.png");

await page.getByRole("button", { name: "About this Project" }).click();
await page.getByRole("heading", { name: "About this Project" }).waitFor();
await shot("knowledge-about.png");

await page.getByRole("button", { name: "Code Explained" }).click();
await page.getByText("Read the code that is actually running").waitFor();
await page.getByRole("tab", { name: "policy_denial_streak" }).click();
await page.getByText("def ", { exact: false }).first().waitFor();
await shot("knowledge-code-explained.png");

await page.getByRole("button", { name: "Tools & Frameworks" }).click();
await shot("knowledge-tools.png");

await page.getByRole("button", { name: "Term Glossary" }).click();
await shot("knowledge-glossary.png");

await page.getByRole("button", { name: "API Explorer" }).click();
await page.getByText("/api/v1/runs/{run_id}/events").first().waitFor();
await shot("api-explorer.png");

await page.getByRole("button", { name: "Check My Understanding" }).click();
await page.getByRole("heading", { name: "Check My Understanding" }).waitFor();
await shot("check-my-understanding.png", false);

const mobile = await browser.newContext({ viewport: { width: 390, height: 844 }, reducedMotion: "reduce", isMobile: true });
const phone = await mobile.newPage();
await phone.goto(baseURL);
await phone.getByLabel("API key").fill(apiKey);
await phone.getByRole("button", { name: "Connect" }).click();
await phone.getByText("Connected as operator").waitFor();
await phone.getByRole("button", { name: /Looping refund agent/ }).click();
await phone.getByText("Halt run").first().waitFor();
await phone.waitForTimeout(3000);
await phone.screenshot({ path: resolve(outDir, "mobile-run-monitor.png"), fullPage: true });
captured += 1;
console.log("captured mobile-run-monitor.png");
await mobile.close();

await browser.close();
console.log(`captured ${captured} screenshots; console errors: ${consoleErrors.length}`);
if (consoleErrors.length) console.log(consoleErrors.slice(0, 5).join("\n"));
