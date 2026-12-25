import assert from "node:assert/strict";
import {chromium} from "playwright";

const browser = await chromium.launch({channel: process.env.BENCHMARK_BROWSER || "msedge"});
try {
  const page = await browser.newPage();
  const url = process.env.BENCHMARK_URL || "http://127.0.0.1:8000";
  if (process.env.BENCHMARK_VERIFY_LIVE_READY === "1") {
    await page.goto(url);
    await page.getByLabel("Провайдер").selectOption("Codex");
    await page.getByRole("button", {name: "Проверить подключение Codex"}).click();
    await page.getByRole("status").getByText("Готово", {exact: true}).waitFor();
  }
  await page.route("**/api/providers/codex", route => route.fulfill({
    json: {ready: false, model: "gpt-6.2-sol", reason: "AUTH_REQUIRED"},
  }));
  await page.route("**/api/providers/ollama", route => route.fulfill({
    json: {ready: true, model: "qwen2.5-coder:3b", digest: "fixture"},
  }));
  await page.route("**/api/providers/codex/login", route => {
    assert.equal(route.request().method(), "POST");
    assert.equal(route.request().headers()["x-benchmark-intent"], "chatgpt-device-login");
    return route.fulfill({
      json: {url: "https://auth.openai.com/codex/device", user_code: "TEST-ONLY"},
    });
  });
  await page.goto(url);
  await page.getByLabel("Провайдер").selectOption("Codex");
  await page.getByText("GPT-6.2 Sol", {exact: true}).waitFor();
  await page.getByRole("button", {name: "Проверить подключение Codex"}).click();
  await page.getByText("Войдите в ChatGPT через сервис генерации WSL.", {exact: true}).waitFor();
  const pilot = page.getByRole("button", {name: "Запустить пилот BugsInPy"});
  await page.locator('#pilot-protocol').selectOption('legacy');
  assert(await pilot.isDisabled());
  await page.getByRole("button", {name: "Войти в ChatGPT"}).click();
  await page.getByText("TEST-ONLY", {exact: true}).waitFor();
  assert.equal(await page.getByRole("link", {name: "Открыть страницу входа ChatGPT"}).getAttribute("href"),
    "https://auth.openai.com/codex/device");
  await page.getByLabel("Провайдер").selectOption("Mock");
  assert.equal(await page.getByText("TEST-ONLY", {exact: true}).count(), 0);
  assert(await pilot.isEnabled());
  await page.getByLabel("Провайдер").selectOption("Ollama");
  await page.getByRole("button", {name: "Проверить подключение Ollama"}).click();
  await page.getByText("Подключено qwen2.5-coder:3b / fixture", {exact: true}).waitFor();
  assert(await pilot.isEnabled());
  await page.getByLabel("Провайдер").selectOption("Codex");
  assert(await pilot.isDisabled());
  console.log("Independent provider statuses, selected-provider admission and sign-in UI passed.");
} finally {
  await browser.close();
}
