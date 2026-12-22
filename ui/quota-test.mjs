import assert from 'node:assert/strict';
import {writeFile} from 'node:fs/promises';
import {chromium} from 'playwright';
const base = process.env.BENCHMARK_URL || 'http://127.0.0.1:8000';
const browser = await chromium.launch({channel: process.env.BENCHMARK_BROWSER || 'msedge'});
try {
  const page = await browser.newPage();
  const completed = page.getByRole('article').filter({
    has: page.getByRole('heading', {name: 'Завершение', exact: true}),
  });
  await page.goto(base);
  await page.getByLabel('Провайдер', {exact: true}).selectOption('Mock');
  await page.getByLabel('Сценарий Mock', {exact: true}).selectOption('quota_recover');
  await page.getByRole('button', {name: 'Запустить контрольный тест', exact: true}).click();
  await page.getByText('Ожидание квоты', {exact: true}).first().waitFor();
  await page.getByText(/Время восстановления неизвестно/).first().waitFor();
  await completed.getByText('Fixture check passed.', {exact: true}).waitFor();
  const id = new URL(page.url()).searchParams.get('run');
  const quota = await (await page.request.get(`${base}/api/runs/${id}`)).json();
  assert.equal(quota.events.filter(e => e.stage === 'attempt_started').length, 3);
  const frozen = await page.getByText(/^Ожидание квоты /).allTextContents();
  await page.waitForTimeout(400);
  assert.deepEqual(await page.getByText(/^Ожидание квоты /).allTextContents(), frozen);
  await page.goto(base);
  await page.getByLabel('Провайдер', {exact: true}).selectOption('Mock');
  await page.getByLabel('Сценарий Mock', {exact: true}).selectOption('unknown_error');
  await page.getByRole('button', {name: 'Запустить контрольный тест', exact: true}).click();
  await page.getByRole('button', {name: 'Повторить в пределах оставшегося бюджета'}).click();
  await completed.getByText('Fixture check passed.', {exact: true}).waitFor();
  const resumedId = new URL(page.url()).searchParams.get('run');
  const resumed = await (await page.request.get(`${base}/api/runs/${resumedId}`)).json();
  const attempts = resumed.events.filter(e => e.stage === 'attempt_started');
  assert(attempts[1].generation_budget < attempts[0].generation_budget);
  await writeFile('checks/quota/ui-results.json', JSON.stringify({quota, resumed}, null, 2));
  console.log('Quota wait/recovery and nonquota residual-budget UI passed');
} finally { await browser.close(); }
