import assert from 'node:assert/strict';
import {writeFile} from 'node:fs/promises';
import {chromium} from 'playwright';

const base = process.env.BENCHMARK_URL || 'http://127.0.0.1:8000';
const browser = await chromium.launch({channel: process.env.BENCHMARK_BROWSER || 'msedge'});
try {
  const page = await browser.newPage();
  await page.goto(base);
  await page.getByLabel('Provider', {exact: true}).selectOption('Ollama');
  await page.getByLabel('Method', {exact: true}).selectOption('C');
  await page.getByRole('button', {name: 'Run BugsInPy pilot'}).click();
  await page.getByRole('heading', {name: 'generation_event', exact: true}).first().waitFor();
  await page.getByRole('button', {name: 'Cancel generation'}).click();
  await page.getByText('CANCELLED', {exact: true}).first().waitFor();
  const id = new URL(page.url()).searchParams.get('run');
  const record = await (await page.request.get(`${base}/api/runs/${id}`)).json();
  assert.equal(record.events.at(-1).reason, 'CANCELLED');
  assert(!record.events.some(event => event.stage === 'buggy'));
  await writeFile('checks/ollama/results/ui-cancellation.json', JSON.stringify(record, null, 2));
  console.log('Ollama UI active cancellation passed', id);
} finally { await browser.close(); }
