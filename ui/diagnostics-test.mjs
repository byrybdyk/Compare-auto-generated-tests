import assert from 'node:assert/strict';
import {chromium} from 'playwright';

const base = process.env.BENCHMARK_URL || 'http://127.0.0.1:8000';
const browser = await chromium.launch({channel: process.env.BENCHMARK_BROWSER || 'msedge'});
try {
  const page = await browser.newPage();
  const errors = [];
  const requests = [];
  page.on('pageerror', failure => errors.push(failure.message));
  page.on('request', request => requests.push(new URL(request.url())));
  const archive = await (await page.request.get(base + '/api/sessions/archived/report?compact=true')).json();
  const run = archive.runs[0].id;
  await page.goto(`${base}/?view=reports&session=archived&run=${run}`);
  const report = page.getByRole('region', {name: 'Session comparison'});
  await report.getByText('Buggy remaining budget (last recorded estimate)', {exact: true}).waitFor();
  await report.getByText('Fixed remaining budget (last recorded estimate)', {exact: true}).waitFor();
  await report.getByText('Recorded outcome · D UNKNOWN / F UNKNOWN', {exact: true}).waitFor();
  await report.getByRole('table', {name: 'Hypothesis properties'}).first().waitFor();
  await report.getByText('Recheck, Replay and Exploration', {exact: true}).click();
  await report.getByText('Fixed Replay · PASS or FAIL', {exact: true}).waitFor();

  const journal = report.locator('details').filter({has: page.locator('summary', {hasText: /^Primary events$/})}).last();
  await journal.locator('summary').click();
  await journal.getByRole('button', {name: 'Older', exact: true}).waitFor();
  assert.equal(await journal.locator('ol > li').count(), 100);
  await journal.getByRole('button', {name: 'Older', exact: true}).click();
  await journal.getByText('Page 2 · 100 events').waitFor();
  await journal.getByRole('button', {name: 'Newer', exact: true}).click();
  await journal.getByText('Page 1 · 100 events').waitFor();
  await journal.getByLabel('Event category').selectOption('findings');
  await journal.locator('ol > li button').first().click();
  await journal.locator('ol pre').waitFor();
  assert.match(await journal.locator('ol pre').innerText(), /"stage"/);
  assert.equal(requests.filter(url => /\/events\/\d+$/.test(url.pathname)).length, 1);
  assert(requests.filter(url => url.pathname.endsWith('/events')).every(url => url.searchParams.get('preview') === 'true'));
  assert(requests.filter(url => url.pathname.endsWith('/report')).every(url => url.searchParams.get('compact') === 'true'));
  assert(!requests.some(url => url.pathname.endsWith('/stream') || url.pathname === `/api/runs/${run}`));

  await page.goto(base + '/?view=monitor&session=synthetic&run=synthetic');
  const diagnostics = page.getByRole('region', {name: 'Run diagnostics'});
  await diagnostics.getByText('Buggy remaining budget (estimate)', {exact: true}).waitFor();
  await diagnostics.getByText('Primary evidence delivery incomplete', {exact: true}).waitFor();
  assert.match(await diagnostics.getByRole('table', {name: 'Hypothesis properties'}).innerText(), /100000/);
  await page.getByRole('link', {name: 'Open session report'}).click();
  await report.getByRole('heading', {name: 'Intermediate descriptive results', exact: true}).waitFor();
  await report.getByText('Primary evidence delivery incomplete', {exact: true}).waitFor();
  await report.getByText('Mode · Mock (technical)', {exact: true}).waitFor();

  const response = await page.request.post(base + '/api/runs', {data: {provider: 'Mock', budget: 5}});
  assert(response.ok());
  const created = await response.json();
  await page.goto(`${base}/?view=monitor&session=${created.session_id}&run=${created.id}`);
  await page.getByRole('heading', {name: 'completed', exact: true}).waitFor();
  await diagnostics.getByText('Mode · Mock (technical)', {exact: true}).waitFor();
  assert.deepEqual(errors, []);
  console.log('Archived diagnostics, bounded requests, journal filters, partial evidence and Mock passed.');
} finally {
  await browser.close();
}
