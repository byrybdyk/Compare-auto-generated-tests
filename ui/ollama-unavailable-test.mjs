import {chromium} from 'playwright';
import {writeFile} from 'node:fs/promises';
const base = process.env.BENCHMARK_URL || 'http://127.0.0.1:8000';
const browser = await chromium.launch({channel: process.env.BENCHMARK_BROWSER || 'msedge'});
try {
  const page = await browser.newPage();
  await page.goto(base);
  await page.getByLabel('Провайдер', {exact: true}).selectOption('Ollama');
  await page.getByRole('button', {name: 'Проверить подключение Ollama'}).click();
  await page.getByText('Ollama недоступна: SERVICE_UNAVAILABLE', {exact: true}).waitFor();
  const status = await (await page.request.get(`${base}/api/providers/ollama`)).json();
  await writeFile('checks/ollama/results/ui-unavailable.json', JSON.stringify(status, null, 2));
  await page.getByLabel('Провайдер', {exact: true}).selectOption('Mock');
  await page.getByRole('button', {name: 'Запустить контрольный тест', exact: true}).click();
  await page.locator('article').getByText('Fixture check passed.', {exact: true}).waitFor();
  console.log('Real Ollama unavailability and independent Mock UI passed');
} finally { await browser.close(); }
