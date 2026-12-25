import assert from 'node:assert/strict';
import { writeFile } from 'node:fs/promises';
import { chromium } from 'playwright';

const base = process.env.BENCHMARK_URL || 'http://127.0.0.1:8000';
const browser = await chromium.launch({channel: process.env.BENCHMARK_BROWSER || 'msedge'});
try {
  const page = await browser.newPage();
  await page.goto(base);
  await page.getByLabel('Провайдер', {exact: true}).selectOption('Ollama');
  await page.route('**/api/providers/ollama', route => route.fulfill({json: {ready: false, reason: 'SERVICE_UNAVAILABLE'}}));
  await page.getByRole('button', {name: 'Проверить подключение Ollama'}).click();
  await page.getByText('Ollama недоступна: SERVICE_UNAVAILABLE', {exact: true}).waitFor();
  await page.unroute('**/api/providers/ollama');
  await page.getByRole('button', {name: 'Проверить подключение Ollama'}).click();
  await page.getByText(/^Подключено qwen2.5-coder:3b/).waitFor();
  await page.getByLabel('Метод', {exact: true}).selectOption('Both');
  await page.getByLabel('Требования', {exact: true}).selectOption('Both');
  await page.getByRole('button', {name: 'Запустить пилот BugsInPy'}).click();
  await page.waitForURL(url => url.searchParams.has('session'));
  const sessionId = new URL(page.url()).searchParams.get('session');
  let runs;
  const deadline = Date.now() + 4 * 250_000;
  while (Date.now() < deadline) {
    runs = (await (await page.request.get(`${base}/api/sessions/${sessionId}`)).json()).runs;
    if (runs.every(run => run.status === 'COMPLETED')) break;
    await page.waitForTimeout(300);
  }
  assert.equal(runs.length, 4);
  assert(runs.every(run => run.status === 'COMPLETED'));
  const records = [];
  for (const run of runs) {
    records.push(await (await page.request.get(`${base}/api/runs/${run.id}`)).json());
    assert.equal(run.settings.provenance.model, 'qwen2.5-coder:3b');
    assert.equal(run.settings.provenance.parameters.num_ctx, 4096);
  }
  await writeFile('checks/ollama/results/ui-session.json', JSON.stringify({sessionId, runs, records}, null, 2));
  for (const record of records) {
    console.log(record.id, record.events.map(e => e.stage).filter((v, i, a) => a.indexOf(v) === i), record.events.at(-1));
    assert(record.events.some(e => e.stage === 'check'), 'Expected validated artifact');
    assert(record.events.some(e => e.code), 'Expected Runner-bound artifact');
    const terminal = record.events.at(-1);
    assert(terminal.buggy, 'Expected Buggy outcome');
    assert.notEqual(terminal.buggy.status, 'INFRASTRUCTURE_ERROR');
    if (terminal.replays) {
      assert(terminal.exploration, 'Expected Fixed Exploration outcome');
      assert.notEqual(terminal.exploration.status, 'INFRASTRUCTURE_ERROR');
    } else {
      assert(terminal.fixed, 'Expected Fixed outcome');
      assert.notEqual(terminal.fixed.status, 'INFRASTRUCTURE_ERROR');
    }
  }
  console.log('Real Ollama UI A/C Full/Short acceptance passed');
} finally {
  await browser.close();
}
