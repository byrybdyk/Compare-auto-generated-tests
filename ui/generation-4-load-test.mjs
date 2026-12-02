import assert from 'node:assert/strict';
import {performance} from 'node:perf_hooks';
import {chromium} from 'playwright';

const base = process.env.BENCHMARK_URL || 'http://127.0.0.1:18042';
const [session, run, countText] = process.argv.slice(2);
const count = Number(countText);
const browser = await chromium.launch({channel: process.env.BENCHMARK_BROWSER || 'msedge'});
try {
  const page = await browser.newPage();
  const start = performance.now();
  await page.goto(`${base}/?view=monitor&session=${session}&run=${run}`);
  await page.getByRole('heading', {name: 'completed', exact: true}).waitFor();
  const monitorMs = performance.now() - start;
  const control = performance.now();
  const primary = page.locator('details').filter({hasText: 'Primary events'});
  await primary.getByText('Primary events', {exact: true}).click();
  await primary.getByRole('button', {name: 'Older', exact: true}).waitFor();
  const firstPageMs = performance.now() - control;
  await primary.getByRole('button', {name: 'Older', exact: true}).click();
  await primary.getByRole('button', {name: 'Newest', exact: true}).waitFor();
  await primary.getByText('Primary events', {exact: true}).click();
  const reportStart = performance.now();
  await page.getByRole('link', {name: 'Open session report', exact: true}).click();
  const findings = page.getByRole('navigation', {name: 'Failing input pages'});
  await findings.waitFor();
  assert.match(await findings.innerText(), new RegExp(`1.100 of ${count}`));
  const last = performance.now();
  await findings.getByRole('button', {name: 'Last', exact: true}).click();
  assert.match(await findings.innerText(), new RegExp(`${count - 99}.${count} of ${count}`));
  assert.equal(await page.locator('.report-inputs > li').count(), 100);
  assert.match(await page.locator('.report-inputs > li').last().innerText(), new RegExp(String(count - 1)));
  console.log(JSON.stringify({count, monitor_ms: monitorMs, first_page_ms: firstPageMs,
    report_last_page_ms: performance.now() - last, report_total_ms: performance.now() - reportStart}));
} finally {
  await browser.close();
}
