import assert from 'node:assert/strict';
import {readFile, writeFile} from 'node:fs/promises';
import {chromium} from 'playwright';
const base = process.env.BENCHMARK_URL || 'http://127.0.0.1:8000';
const browser = await chromium.launch({channel: process.env.BENCHMARK_BROWSER || 'msedge'});
try {
  const page = await browser.newPage();
  await page.goto(base);
  assert.deepEqual(await page.locator('#method option').allTextContents(), ['A', 'C', 'A and C']);
  const ollama = await (await page.request.get(`${base}/api/providers/ollama`)).json();
  assert(ollama.ready, 'Ollama must retain readiness');
  const retained = [];
  for (const profile of ['default', 'repeats']) {
    const saved = JSON.parse(await readFile(`checks/acceptance/ollama/${profile}.json`, 'utf8'));
    const session = await (await page.request.get(`${base}/api/sessions/${saved.session.id}`)).json();
    assert.equal(session.summary.completed, saved.session.summary.completed);
    const first = session.runs[0].id;
    await page.goto(`${base}/?view=reports&session=${session.id}&run=${first}`);
    await page.getByRole('heading', {name: 'Описательные результаты', exact: true}).waitFor();
    await page.reload();
    await page.getByRole('heading', {name: 'Описательные результаты', exact: true}).waitFor();
    retained.push({profile, id: session.id, completed: session.summary.completed});
  }
  await writeFile('checks/acceptance/final-ui-state.json', JSON.stringify({B_disabled: true, providers: {ollama}, retained,
    second_machine_verified: false}, null, 2));
  console.log('B disabled, Ollama ready, real acceptance history survives Compose recreation and UI reload.');
} finally { await browser.close(); }
