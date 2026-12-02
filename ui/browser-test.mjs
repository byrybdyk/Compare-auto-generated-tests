import assert from "node:assert/strict";
import { chromium } from "playwright";

const browser = await chromium.launch({
  channel: process.env.BENCHMARK_BROWSER || "msedge",
});
try {
  const page = await browser.newPage();
  const completed = page.getByRole("article").filter({
    has: page.getByRole("heading", {name: "completed", exact: true}),
  });
  await page.goto(process.env.BENCHMARK_URL || "http://127.0.0.1:8000");
  assert.deepEqual(await page.locator("#provider option").evaluateAll(options =>
    options.map(option => option.value)), ["Mock", "Ollama", "Codex"]);
  await page.getByLabel("Independent runs").fill("2");
  await page.getByLabel("Requirements", {exact: true}).selectOption("Both");
  await page.getByText(/Planned runs: 4. Measured time at most 960 seconds/).waitFor();
  await page.getByLabel("Independent runs").fill("1");
  await page.getByLabel("Requirements", {exact: true}).selectOption("Full");
  await page.getByRole("button", { name: "Run experiment" }).click();
  await completed.getByText("Fixture check passed.", { exact: true }).waitFor();
  assert.match(new URL(page.url()).searchParams.get("run"), /^[a-f0-9]{32}$/);
  await page.reload();
  await completed.getByText("Fixture check passed.", { exact: true }).waitFor();
  await completed.getByText("Buggy PASS", { exact: true }).waitFor();
  await page.getByRole("button", { name: "Run 1 / A / Full / COMPLETED" }).click();
  await completed.getByText("Buggy PASS", { exact: true }).waitFor();
  await page.getByRole("link", {name: "New Experiment", exact: true}).click();
  await page.getByRole("button", { name: "Run BugsInPy pilot" }).click();
  await completed.getByText("Fixed PASS", { exact: true }).waitFor();
  await completed.getByText("Buggy FAIL", { exact: true }).waitFor();
  await completed.getByRole("link", { name: "Download Mock ZIP" }).waitFor();
  await page.getByRole("link", {name: "New Experiment", exact: true}).click();
  await page.getByLabel("Method", {exact: true}).selectOption("Both");
  await page.getByText(/Planned runs: 2/).waitFor();
  await page.getByLabel("Method", {exact: true}).selectOption("C");
  await page.getByRole("button", { name: "Run BugsInPy pilot" }).click();
  await completed.getByText("Replay resolved", {exact: true}).waitFor();
  await completed.getByText("D 1 / F 0", {exact: true}).waitFor();
  await completed.getByText("Exploration PASS", {exact: true}).waitFor();
  console.log("Browser fixture, pilot, replay and exploration passed.");
} finally {
  await browser.close();
}
