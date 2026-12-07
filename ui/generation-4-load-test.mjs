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
  const report = page.getByRole('region', {name: 'Session comparison'});
  const reportJournal = report.locator('details').filter({has: page.locator('summary', {hasText: /^Primary events$/})}).last();
  await reportJournal.locator('summary').click();
  await reportJournal.getByLabel('Event category').selectOption('findings');
  const findings = reportJournal.getByRole('navigation', {name: 'Primary event pages'});
  await findings.getByText('Page 1 · 100 events').waitFor();
  const next = performance.now();
  await findings.getByRole('button', {name: 'Older', exact: true}).click();
  await findings.getByText('Page 2 · 100 events').waitFor();
  assert.equal(await reportJournal.locator('ol > li').count(), 100);
  console.log(JSON.stringify({count, monitor_ms: monitorMs, first_page_ms: firstPageMs,
    report_next_page_ms: performance.now() - next, report_total_ms: performance.now() - reportStart}));
} finally {
  await browser.close();
}
