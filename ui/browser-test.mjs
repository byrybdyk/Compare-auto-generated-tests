import assert from "node:assert/strict";
import { chromium } from "playwright";

const browser = await chromium.launch({
  channel: process.env.BENCHMARK_BROWSER || "msedge",
});
try {
  const page = await browser.newPage();
  await page.goto(process.env.BENCHMARK_URL || "http://127.0.0.1:8000");
  assert.deepEqual(await page.locator("#provider option").evaluateAll(options =>
    options.map(option => option.value)), ["Mock", "Ollama"]);
  await page.getByLabel("Independent runs").fill("2");
  await page.getByLabel("Requirements", {exact: true}).selectOption("Both");
  await page.getByText(/Planned runs: 4. Measured time at most 960 seconds/).waitFor();
  await page.getByLabel("Independent runs").fill("1");
  await page.getByLabel("Requirements", {exact: true}).selectOption("Full");
  await page.getByRole("button", { name: "Run experiment" }).click();
  await page.getByText("Fixture check passed.", { exact: true }).waitFor();
  assert.match(new URL(page.url()).searchParams.get("run"), /^[a-f0-9]{32}$/);
  await page.reload();
  await page.getByText("Fixture check passed.", { exact: true }).waitFor();
  await page.getByText("Buggy PASS", { exact: true }).waitFor();
  await page.getByRole("button", { name: "Run 1 / A / Full / COMPLETED" }).click();
  await page.getByText("Buggy PASS", { exact: true }).waitFor();
  await page.getByRole("link", {name: "New Experiment", exact: true}).click();
  await page.getByRole("button", { name: "Run BugsInPy pilot" }).click();
  await page.getByText("Fixed PASS", { exact: true }).waitFor();
  await page.getByText("Buggy FAIL", { exact: true }).waitFor();
  await page.getByRole("link", { name: "Download Mock ZIP" }).waitFor();
  await page.getByRole("link", {name: "New Experiment", exact: true}).click();
  await page.getByLabel("Method", {exact: true}).selectOption("Both");
  await page.getByText(/Planned runs: 2/).waitFor();
  await page.getByLabel("Method", {exact: true}).selectOption("C");
  await page.getByRole("button", { name: "Run BugsInPy pilot" }).click();
  await page.getByText("Replay resolved", {exact: true}).waitFor();
  await page.getByText("D 1 / F 0", {exact: true}).waitFor();
  await page.getByText("Exploration PASS", {exact: true}).waitFor();
  console.log("Browser fixture, pilot, replay and exploration passed.");
} finally {
  await browser.close();
}
