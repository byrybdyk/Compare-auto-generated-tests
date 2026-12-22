import assert from 'node:assert/strict';
import {readFile, writeFile, stat} from 'node:fs/promises';
import {chromium} from 'playwright';
const base = process.env.BENCHMARK_URL || 'http://127.0.0.1:8000';
const browser = await chromium.launch({channel: process.env.BENCHMARK_BROWSER || 'msedge'});
let blocker;
try {
  const page = await browser.newPage();
  const saved = JSON.parse(await readFile(process.argv[2] ?? 'checks/reporting/results.json', 'utf8'));
  const run = saved.report.runs[0].id;
  await page.goto(`${base}/?view=reports&session=${saved.session_id}&run=${run}`);
  const comparison = page.getByRole('region', {name: 'Сравнение прогонов сессии'});
  await comparison.getByRole('heading', {name: 'Описательные результаты', exact: true}).waitFor();
  await page.getByText('ID эксперимента', {exact: true}).waitFor();
  assert.equal(await page.locator('code.session-id').first().textContent(), saved.session_id);
  assert.equal(await comparison.getByText('Mock · технические проверки вне научной выборки.', {exact: true}).count(), 2);
  assert.equal(await comparison.locator('tbody tr').count(), 4);
  const firstRun = comparison.locator('.report-run').first();
  const secondRun = comparison.locator('.report-run').nth(1);
  if (!(await firstRun.evaluate(run => run.open))) await firstRun.locator('summary').first().click();
  await comparison.getByRole('heading', {name: 'Воспроизводимость', exact: true}).first().waitFor();
  await firstRun.getByRole('heading', {name: 'Входы с ошибками', exact: true}).waitFor();
  await firstRun.getByRole('heading', {name: 'Код тестов', exact: true}).waitFor();
  const full = saved.report.runs[0].events.find(event => event.stage === 'context').requirements;
  const short = saved.report.runs[1].events.find(event => event.stage === 'context').requirements;
  assert.notEqual(full, short);
  assert.equal(await firstRun.locator('.report-requirements').textContent(), full);
  assert.equal(await secondRun.locator('.report-requirements').textContent(), short);
  await comparison.getByText('Сравнить полные и краткие требования', {exact: true}).click();
  assert.deepEqual(await comparison.locator('.report-requirements-comparison pre').allTextContents(), [full, short]);
  assert.match(await firstRun.locator('pre code').innerText(), /def oracle/);
  assert.match(await firstRun.locator('.report-inputs').innerText(), /enabled/);
  assert.match(await firstRun.locator('.report-timing').filter({hasText: 'Прошедшее время'}).innerText(), /Прошедшее время\s+[\d.]+ s/);
  const download = page.waitForEvent('download');
  await page.getByRole('link', {name: 'Скачать ZIP сессии', exact: true}).click();
  assert((await stat(await (await download).path())).size > 0);

  blocker = await (await page.request.post(`${base}/api/runs`, {data: {scenario: 'unknown_error'}})).json();
  const deadline = Date.now() + 10_000;
  while (Date.now() < deadline) {
    const record = await (await page.request.get(`${base}/api/runs/${blocker.id}`)).json();
    if (record.events.at(-1).stage === 'provider_paused') break;
    await page.waitForTimeout(30);
  }
  const zero = await (await page.request.post(`${base}/api/runs`, {data: {provider: 'Mock', defect: 'youtube-dl-1'}})).json();
  await page.request.post(`${base}/api/sessions/${zero.session_id}/cancel`, {headers: {'X-Benchmark-Intent': 'cancel-session'}});
  await page.goto(`${base}/?view=reports&session=${zero.session_id}&run=${zero.id}`);
  await comparison.getByRole('heading', {name: 'Промежуточные описательные результаты', exact: true}).waitFor();
  assert.equal(await comparison.locator('tbody tr td').filter({hasText: /^N\/A$/}).count(), 8);
  const report = await (await page.request.get(`${base}/api/sessions/${zero.session_id}/report`)).json();
  assert.equal(report.summary.started, 0);
  assert.equal(report.scientific_groups.length, 0);
  if (process.env.BENCHMARK_CHECK_LEGACY_OLLAMA === '1') {
    const legacy = JSON.parse(await readFile('checks/ollama/results/ui-session.json', 'utf8'));
    const realReport = await (await page.request.get(`${base}/api/sessions/${legacy.sessionId}/report`)).json();
    assert.equal(realReport.scientific_groups.length, 4);
    for (const original of legacy.records) {
      const actual = realReport.runs.find(item => item.id === original.id);
      assert.deepEqual(actual.metrics, original.events.at(-1).metrics);
      assert(actual.generation_seconds > 0, 'Retained historical G must survive report aggregation');
    }
    await writeFile('checks/reporting/legacy-ollama.json', JSON.stringify(realReport, null, 2));
    await writeFile('checks/reporting/legacy-ollama.zip', await (await page.request.get(`${base}/api/sessions/${legacy.sessionId}/export`)).body());
  }
  await writeFile('checks/reporting/ui-results.json', JSON.stringify({completed_session: saved.session_id, zero_report: report, download: true}, null, 2));
  console.log('Report comparison, Mock label, details, ZIP and zero-start N/A UI passed');
} finally {
  if (blocker) {
    const request = await browser.newPage();
    await request.request.post(`${base}/api/sessions/${blocker.session_id}/cancel`, {headers: {'X-Benchmark-Intent': 'cancel-session'}});
  }
  await browser.close();
}
