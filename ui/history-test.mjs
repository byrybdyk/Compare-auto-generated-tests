import assert from "node:assert/strict";
import { chromium } from "playwright";

const browser = await chromium.launch({channel: process.env.BENCHMARK_BROWSER || "msedge"});
try {
  const page = await browser.newPage({viewport: {width: 390, height: 844}});
  await page.goto(process.env.BENCHMARK_URL || "http://127.0.0.1:8000");
  const active = await page.evaluate(async () => {
    const response = await fetch("/api/runs", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({scenario: "timeout", budget: 5}),
    });
    return (await response.json()).session_id;
  });
  await page.getByRole("link", {name: "Ход выполнения", exact: true}).click();
  await page.getByRole("article").filter({hasText: active}).getByRole("link", {name: "Открыть ход выполнения"}).click();
  assert.equal(new URL(page.url()).searchParams.get("session"), active);
  await page.getByRole("link", {name: "Новый эксперимент", exact: true}).click();
  await page.getByRole("button", {name: "Показать входные данные пилота"}).click();
  await page.getByRole("tab", {name: "Код Buggy"}).click();
  await page.getByText(/def match_str/).waitFor();
  await page.getByRole("tab", {name: "Краткие"}).click();
  await page.getByText(/Apply a filter expression/).waitFor();
  await page.getByRole("tab", {name: "Полные"}).click();
  await page.getByText(/numeric literals can use/i).waitFor();
  assert.deepEqual(await page.locator("#method option").allTextContents(), ["A", "C", "A и C"]);
  await page.getByLabel("Провайдер", {exact: true}).selectOption("Mock");
  await page.getByLabel("Метод", {exact: true}).selectOption("A");
  await page.locator("#pilot-protocol").selectOption("legacy");
  await page.getByLabel("Бюджет прогона T (секунды)").fill("25");
  await page.getByLabel("Требования", {exact: true}).selectOption("Short");
  await page.getByRole("button", {name: "Запустить пилот BugsInPy"}).click();
  await page.getByRole("heading", {name: "Ход выполнения"}).waitFor();
  const runId = new URL(page.url()).searchParams.get("run");
  const session = new URL(page.url()).searchParams.get("session");
  assert.ok(session);
  await page.getByText("D 1 / F 0", {exact: true}).waitFor();
  await page.getByRole("link", {name: "Эксперименты", exact: true}).click();
  const row = page.getByRole("article").filter({hasText: session});
  await row.getByRole("link", {name: "Открыть отчёт"}).click();
  await page.getByRole("heading", {name: "Отчёты"}).waitFor();
  const sessionZip = page.getByRole("link", {name: "Скачать ZIP сессии", exact: true});
  await sessionZip.waitFor();
  assert.equal(await sessionZip.getAttribute("href"), `/api/sessions/${session}/export`);
  await page.goto(new URL(`?run=${runId}`, page.url()).href);
  await page.getByRole("heading", {name: "Ход выполнения"}).waitFor();
  await page.getByRole("link", {name: "Скачать Mock ZIP"}).waitFor();
  await page.getByRole("link", {name: "Эксперименты", exact: true}).click();
  await row.getByRole("link", {name: "Копировать настройки"}).click();
  await page.waitForFunction(() => document.querySelector("input[type=number]")?.value === "25");
  assert.equal(await page.getByLabel("Бюджет прогона T (секунды)").inputValue(), "25");
  assert.equal(await page.getByLabel("Требования", {exact: true}).inputValue(), "Short");
  await page.getByRole("button", {name: "Тёмная тема"}).click();
  assert.equal(await page.locator("html").getAttribute("data-theme"), "dark");
  await page.reload();
  assert.equal(await page.locator("html").getAttribute("data-theme"), "dark");
  await page.getByRole("button", {name: "Светлая тема"}).click();
  assert.equal(await page.locator("html").getAttribute("data-theme"), "light");
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
  await page.getByRole("button", {name: "Запустить пилот BugsInPy"}).click();
  await page.getByRole("heading", {name: "Ход выполнения"}).waitFor();
  const copiedId = new URL(page.url()).searchParams.get("session");
  assert.notEqual(copiedId, session);
  const settings = await page.evaluate(async sessionId => {
    const response = await fetch(`/api/sessions/${sessionId}`);
    return (await response.json()).runs[0].settings;
  }, copiedId);
  assert.equal(settings.budget, 25);
  assert.equal(settings.defect, "youtube-dl-1");
  assert.deepEqual(settings.requirements, ["Short"]);
  await page.getByText("D 1 / F 0", {exact: true}).waitFor();
  console.log("Experiment history, settings, preview, navigation and themes passed.");
} finally {
  await browser.close();
}
