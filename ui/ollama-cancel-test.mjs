import assert from 'node:assert/strict';
import {writeFile} from 'node:fs/promises';
import {chromium} from 'playwright';

const base = process.env.BENCHMARK_URL || 'http://127.0.0.1:8000';
const browser = await chromium.launch({channel: process.env.BENCHMARK_BROWSER || 'msedge'});
try {
  const page = await browser.newPage();
  await page.goto(base);
  await page.getByLabel('Провайдер', {exact: true}).selectOption('Ollama');
  await page.getByLabel('Метод', {exact: true}).selectOption('C');
  await page.getByLabel('Требования', {exact: true}).selectOption('Full');
  await page.getByRole('button', {name: 'Запустить пилот BugsInPy'}).click();
  await page.getByRole('heading', {name: 'Событие генерации', exact: true}).first().waitFor();
  await page.getByRole('button', {name: 'Отменить сессию', exact: true}).click();
  await page.getByText('USER_CANCELLED', {exact: true}).first().waitFor();
  const id = new URL(page.url()).searchParams.get('run');
  const record = await (await page.request.get(`${base}/api/runs/${id}`)).json();
  const deadline = Date.now() + 40_000;
  let final = record;
  while (final.events.at(-1).stage !== 'completed' && Date.now() < deadline) {
    await page.waitForTimeout(100);
    final = await (await page.request.get(`${base}/api/runs/${id}`)).json();
  }
  assert.equal(final.events.at(-1).reason, 'USER_CANCELLED');
  assert.equal(final.events.at(-1).status, 'CANCELLED_DURING_EXECUTION');
  assert(final.events.some(event => event.stage === 'provider_cleanup_probe'));
  assert(!final.events.some(event => event.stage === 'buggy'));
  await writeFile(process.env.BENCHMARK_CANCEL_OUTPUT || 'checks/cancellation/ollama-ui.json', JSON.stringify(final, null, 2));
  console.log('Ollama UI active cancellation passed', id);
} finally { await browser.close(); }
