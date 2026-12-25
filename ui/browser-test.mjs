import assert from "node:assert/strict";
import { chromium } from "playwright";

const browser = await chromium.launch({
  channel: process.env.BENCHMARK_BROWSER || "msedge",
});
try {
  const page = await browser.newPage();
  const completed = page.getByRole("article").filter({
    has: page.getByRole("heading", {name: "Завершение", exact: true}),
  });
  await page.goto(process.env.BENCHMARK_URL || "http://127.0.0.1:8000");
  assert.deepEqual(await page.locator("#provider option").evaluateAll(options =>
    options.map(option => option.value)), ["Mock", "Ollama", "Codex"]);
  await page.getByLabel("Провайдер", {exact: true}).selectOption("Mock");
  await page.locator('#pilot-protocol').selectOption('legacy');
  await page.getByLabel("Метод", {exact: true}).selectOption("A");
  await page.getByLabel("Независимые прогоны").fill("2");
  await page.getByLabel("Требования", {exact: true}).selectOption("Both");
  await page.getByText(/Запланировано прогонов: 4. Оценка учтённого времени до 960 с/).waitFor();
  await page.getByLabel("Независимые прогоны").fill("1");
  await page.getByLabel("Требования", {exact: true}).selectOption("Full");
  await page.getByRole("button", { name: "Запустить контрольный тест" }).click();
  await completed.getByText("Fixture check passed.", { exact: true }).waitFor();
  assert.match(new URL(page.url()).searchParams.get("run"), /^[a-f0-9]{32}$/);
  await page.reload();
  await completed.getByText("Fixture check passed.", { exact: true }).waitFor();
  await completed.getByText("Buggy Пройдено", { exact: true }).waitFor();
  await page.getByRole("button", { name: "Прогон 1 / A / Полные / Завершён" }).click();
  await completed.getByText("Buggy Пройдено", { exact: true }).waitFor();
  await page.getByRole("link", {name: "Новый эксперимент", exact: true}).click();
  await page.getByLabel("Провайдер", {exact: true}).selectOption("Mock");
  await page.locator('#pilot-protocol').selectOption('legacy');
  await page.getByLabel("Метод", {exact: true}).selectOption("A");
  await page.getByLabel("Требования", {exact: true}).selectOption("Full");
  await page.getByRole("button", { name: "Запустить пилот BugsInPy" }).click();
  await completed.getByText("Fixed Пройдено", { exact: true }).waitFor();
  await completed.getByText("Buggy Не пройдено", { exact: true }).waitFor();
  await completed.getByRole("link", { name: "Скачать Mock ZIP" }).waitFor();
  await page.getByRole("link", {name: "Новый эксперимент", exact: true}).click();
  await page.getByLabel("Провайдер", {exact: true}).selectOption("Mock");
  await page.locator('#pilot-protocol').selectOption('legacy');
  await page.getByLabel("Требования", {exact: true}).selectOption("Full");
  await page.getByLabel("Метод", {exact: true}).selectOption("Both");
  await page.getByText(/Запланировано прогонов: 2/).waitFor();
  await page.getByLabel("Метод", {exact: true}).selectOption("C");
  await page.getByRole("button", { name: "Запустить пилот BugsInPy" }).click();
  await completed.getByText("Повторное исполнение завершено", {exact: true}).waitFor();
  await completed.getByText("D 1 / F 0", {exact: true}).waitFor();
  await completed.getByText("Исследование Пройдено", {exact: true}).waitFor();
  console.log("Browser fixture, pilot, replay and exploration passed.");
} finally {
  await browser.close();
}
