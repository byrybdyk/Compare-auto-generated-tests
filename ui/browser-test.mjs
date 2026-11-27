import assert from "node:assert/strict";
import { chromium } from "playwright";

const browser = await chromium.launch({
  channel: process.env.BENCHMARK_BROWSER || "msedge",
});
try {
  const page = await browser.newPage();
  await page.goto(process.env.BENCHMARK_URL || "http://127.0.0.1:8000");
  await page.getByRole("button", { name: "Run experiment" }).click();
  await page.getByText("Fixture check passed.", { exact: true }).waitFor();
  assert.match(page.url(), /\?run=[a-f0-9]{32}$/);
  await page.reload();
  await page.getByText("Fixture check passed.", { exact: true }).waitFor();
  await page.getByText("PASS", { exact: true }).waitFor();
  console.log("Browser run and persisted result passed.");
} finally {
  await browser.close();
}
