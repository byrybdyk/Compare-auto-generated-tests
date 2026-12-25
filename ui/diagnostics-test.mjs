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
  const report = page.getByRole('region', {name: 'Сравнение прогонов сессии'});
  await report.getByText('Buggy · последняя оценка остатка бюджета', {exact: true}).waitFor();
  await report.getByText('Fixed · последняя оценка остатка бюджета', {exact: true}).waitFor();
  await report.getByText('Записанный результат · D UNKNOWN / F UNKNOWN', {exact: true}).waitFor();
  await report.getByRole('table', {name: 'Свойства Hypothesis'}).first().waitFor();
  await report.getByText('Перепроверка, повторное исполнение и исследование', {exact: true}).click();
  await report.getByText('Повторное исполнение на Fixed · есть результат', {exact: true}).waitFor();

  const journal = report.locator('details').filter({has: page.locator('summary', {hasText: /^Первичные события$/})}).last();
  await journal.locator('summary').click();
  await journal.getByRole('button', {name: 'Older', exact: true}).waitFor();
  assert.equal(await journal.locator('ol > li').count(), 100);
  await journal.getByRole('button', {name: 'Older', exact: true}).click();
  await journal.getByText('Страница 2 · 100 событий').waitFor();
  await journal.getByRole('button', {name: 'Newer', exact: true}).click();
  await journal.getByText('Страница 1 · 100 событий').waitFor();
  await journal.getByLabel('Категория событий').selectOption('findings');
  await journal.locator('ol > li button').first().click();
  await journal.locator('ol pre').waitFor();
  assert.match(await journal.locator('ol pre').innerText(), /"stage"/);
  assert.equal(requests.filter(url => /\/events\/\d+$/.test(url.pathname)).length, 1);
  assert(requests.filter(url => url.pathname.endsWith('/events')).every(url => url.searchParams.get('preview') === 'true'));
  assert(requests.filter(url => url.pathname.endsWith('/report')).every(url => url.searchParams.get('compact') === 'true'));
  assert(!requests.some(url => url.pathname.endsWith('/stream') || url.pathname === `/api/runs/${run}`));

  await page.goto(base + '/?view=monitor&session=synthetic&run=synthetic');
  const diagnostics = page.getByRole('region', {name: 'Диагностика прогона'});
  await diagnostics.getByText('Buggy · оценка остатка бюджета', {exact: true}).waitFor();
  await diagnostics.getByText('Доставка первичных событий неполная', {exact: true}).waitFor();
  assert.match(await diagnostics.getByRole('table', {name: 'Свойства Hypothesis'}).innerText(), /100000/);
  await page.getByRole('link', {name: 'Открыть отчёт сессии'}).click();
  await report.getByRole('heading', {name: 'Промежуточные описательные результаты', exact: true}).waitFor();
  await report.getByText('Доставка первичных событий неполная', {exact: true}).waitFor();
  await report.getByText('Режим · Mock (технический)', {exact: true}).waitFor();

  const response = await page.request.post(base + '/api/runs', {data: {provider: 'Mock', budget: 5}});
  assert(response.ok());
  const created = await response.json();
  await page.goto(`${base}/?view=monitor&session=${created.session_id}&run=${created.id}`);
  await page.getByRole('heading', {name: 'Завершение', exact: true}).waitFor();
  await diagnostics.getByText('Режим · Mock (технический)', {exact: true}).waitFor();
  assert.deepEqual(errors, []);
  console.log('Archived diagnostics, bounded requests, journal filters, partial evidence and Mock passed.');
} finally {
  await browser.close();
}
