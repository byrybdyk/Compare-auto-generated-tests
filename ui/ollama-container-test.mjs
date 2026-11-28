import assert from 'node:assert/strict';
import {writeFile} from 'node:fs/promises';
import {chromium} from 'playwright';
const base = process.env.BENCHMARK_URL || 'http://127.0.0.1:8000';
const browser = await chromium.launch({channel: process.env.BENCHMARK_BROWSER || 'msedge'});
try {
  const page = await browser.newPage();
  await page.goto(base);
  await page.getByLabel('Provider', {exact: true}).selectOption('Ollama');
  await page.getByRole('button', {name: 'Check Ollama connection', exact: true}).click();
  await page.getByText(/^Ready: qwen2.5-coder:3b/).waitFor();
  await page.getByLabel('Method', {exact: true}).selectOption('Both');
  await page.getByLabel('Requirements', {exact: true}).selectOption('Both');
  await page.getByRole('button', {name: 'Run BugsInPy pilot', exact: true}).click();
  await page.waitForURL(url => url.searchParams.has('session'));
  const id = new URL(page.url()).searchParams.get('session');
  const deadline = Date.now() + 4 * 250_000;
  let session;
  while (Date.now() < deadline) {
    session = await (await page.request.get(`${base}/api/sessions/${id}`)).json();
    if (session.summary.terminal === 4 || session.runs.some(run => run.status === 'PAUSED')) break;
    await page.waitForTimeout(200);
  }
  const records = [];
  for (const run of session.runs) records.push(await (await page.request.get(`${base}/api/runs/${run.id}`)).json());
  const report = await (await page.request.get(`${base}/api/sessions/${id}/report`)).json();
  await writeFile('checks/ollama-container/ui-session.json', JSON.stringify({session, records, report}, null, 2));
  await writeFile('checks/ollama-container/ui-session.zip', await (await page.request.get(`${base}/api/sessions/${id}/export`)).body());
  assert.equal(session.summary.completed, 4);
  const executed = new Set();
  for (let index = 0; index < session.runs.length; index++) {
    const run = session.runs[index];
    const events = records[index].events;
    assert.equal(run.attempts, 1);
    assert.equal(run.settings.budget, 120);
    assert.equal(run.settings.provenance.deployment.route, 'http://ollama:11434');
    assert.match(run.settings.provenance.deployment.image, /@sha256:4e0d5daa/);
    assert.match(run.settings.provenance.admitted_environment.gpu, /RTX 2060/);
    const terminal = events.at(-1);
    if (events.some(event => event.stage === 'check') && terminal.buggy && (terminal.fixed || terminal.exploration)) {
      executed.add(run.settings.methods[0]);
      const runtime = events.find(event => event.event?.type === 'completed')?.event.runtime;
      assert(runtime.size_vram > 0 && runtime.context_length === 4096);
    }
    console.log(run.settings.methods[0], run.settings.requirements[0], terminal.reason ?? '', terminal.metrics,
      terminal.buggy?.status, (terminal.fixed ?? terminal.exploration)?.status);
  }
  assert(executed.has('A') && executed.has('C'), 'Both methods must reach the isolated pair; no D/F success criterion');
  await page.reload();
  await page.getByRole('heading', {name: 'Descriptive results', exact: true}).waitFor();
  assert((await (await page.request.get(`${base}/api/providers/codex`)).json()).ready);
  console.log('Actual container Ollama A/C Full/Short UI, report, persistence and saved Codex readiness passed');
} finally { await browser.close(); }
