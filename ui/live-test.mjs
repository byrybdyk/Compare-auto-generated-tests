import assert from 'node:assert/strict';
import {writeFile} from 'node:fs/promises';
import {chromium} from 'playwright';
const base = process.env.BENCHMARK_URL || 'http://127.0.0.1:8000';
const browser = await chromium.launch({channel: process.env.BENCHMARK_BROWSER || 'msedge'});
try {
  const page = await browser.newPage();
  let subscriptions = 0;
  let duplicated = false;
  await page.route('**/stream?*', async route => {
    subscriptions++;
    if (subscriptions === 1) return route.abort('connectionreset');
    const response = await route.fetch({timeout: 15_000});
    const original = await response.text();
    const frames = original.split('\n\n').filter(Boolean);
    duplicated = frames.length > 0;
    await route.fulfill({response, body: frames.flatMap(frame => [frame, frame]).join('\n\n') + '\n\n'});
  });
  const created = await (await page.request.post(`${base}/api/runs`, {data: {scenario: 'timeout', budget: 3}})).json();
  await page.goto(`${base}/?run=${created.id}&session=${created.session_id}&view=monitor`);
  await page.getByRole('heading', {name: 'Завершение', exact: true}).waitFor();
  const record = await (await page.request.get(`${base}/api/runs/${created.id}`)).json();
  assert(subscriptions >= 2 && duplicated, 'Must exercise reconnect and duplicate delivery');
  assert.equal(await page.locator('article h2').count(), record.events.length);
  await page.reload();
  await page.getByRole('heading', {name: 'Завершение', exact: true}).waitFor();
  assert.equal(await page.locator('article h2').count(), record.events.length);

  const next = await (await page.request.post(`${base}/api/runs`, {data: {scenario: 'timeout', budget: 2}})).json();
  const tab = await browser.newPage();
  await tab.goto(`${base}/?run=${next.id}&view=monitor`);
  await tab.getByRole('heading', {name: 'Постановка в очередь', exact: true}).waitFor();
  await tab.close();
  const deadline = Date.now() + 10_000;
  let closed;
  do {
    closed = await (await page.request.get(`${base}/api/runs/${next.id}`)).json();
    if (closed.events.at(-1).stage === 'completed') break;
    await page.waitForTimeout(100);
  } while (Date.now() < deadline);
  assert.equal(closed.events.at(-1).reason, 'BUDGET_EXHAUSTED');
  assert(!closed.events.some(event => event.stage === 'cancellation_requested'));
  await writeFile('checks/live/ui-results.json', JSON.stringify({subscriptions, duplicated, record, closed}, null, 2));
  console.log('SSE reconnect, duplicate delivery, reload and closed-tab independence passed');
} finally { await browser.close(); }
