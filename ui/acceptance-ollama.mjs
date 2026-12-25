import assert from 'node:assert/strict';
import {mkdir, writeFile} from 'node:fs/promises';
import {chromium} from 'playwright';

const base = process.env.BENCHMARK_URL || 'http://127.0.0.1:8000';
const output = 'checks/acceptance/ollama';
await mkdir(output, {recursive: true});
const browser = await chromium.launch({channel: process.env.BENCHMARK_BROWSER || 'msedge'});
const generations = new Set();
const profiles = process.env.BENCHMARK_ACCEPTANCE_PROFILE ? [process.env.BENCHMARK_ACCEPTANCE_PROFILE] : ['default', 'repeats'];
assert(profiles.every(profile => ['default', 'repeats'].includes(profile)));
try {
  const page = await browser.newPage();
  for (const profile of profiles) {
    await page.goto(base);
    await page.getByLabel('Провайдер', {exact: true}).selectOption('Ollama');
    await page.getByRole('button', {name: 'Проверить подключение Ollama', exact: true}).click();
    await page.getByText(/^Подключено qwen2.5-coder:3b/).waitFor();
    assert.equal(await page.getByLabel('Независимые прогоны', {exact: true}).inputValue(), '1');
    if (profile === 'repeats') {
      await page.getByLabel('Независимые прогоны', {exact: true}).fill('3');
      await page.getByLabel('Метод', {exact: true}).selectOption('Both');
      await page.getByLabel('Требования', {exact: true}).selectOption('Both');
    } else {
      await page.getByLabel('Метод', {exact: true}).selectOption('A');
      await page.getByLabel('Требования', {exact: true}).selectOption('Full');
    }
    await page.getByRole('button', {name: 'Запустить пилот BugsInPy', exact: true}).click();
    await page.waitForURL(url => url.searchParams.has('session'));
    const sessionId = new URL(page.url()).searchParams.get('session');
    const expected = profile === 'default' ? 1 : 12;
    let session;
    let previous = -1;
    const deadline = Date.now() + expected * 250_000;
    while (Date.now() < deadline) {
      session = await (await page.request.get(`${base}/api/sessions/${sessionId}`)).json();
      if (session.summary.terminal !== previous) {
        previous = session.summary.terminal;
        console.log(profile, 'terminal', previous, '/', expected);
      }
      if (session.summary.terminal === expected) break;
      if (session.runs.some(run => run.status === 'PAUSED')) break;
      await page.waitForTimeout(200);
    }
    const records = [];
    for (const run of session.runs) records.push(await (await page.request.get(`${base}/api/runs/${run.id}`)).json());
    const report = await (await page.request.get(`${base}/api/sessions/${sessionId}/report`)).json();
    await writeFile(`${output}/${profile}.json`, JSON.stringify({session, records, report}, null, 2));
    await writeFile(`${output}/${profile}.zip`, await (await page.request.get(`${base}/api/sessions/${sessionId}/export`)).body());
    assert.equal(session.runs.length, expected);
    assert(session.runs.every(run => run.status === 'COMPLETED'));
    const executed = new Set();
    for (let index = 0; index < records.length; index++) {
      const record = records[index];
      const run = session.runs[index];
      assert.equal(run.settings.budget, 120);
      assert.equal(run.attempts, 1);
      assert.equal(run.settings.provenance.model, 'qwen2.5-coder:3b');
      assert.equal(run.settings.provenance.digest, 'f72c60cabf6237b07f6e632b2c48d533cef25eda2efbd34bed21c5e9c01e6225');
      const ids = record.events.filter(event => event.stage === 'generation_session').map(event => event.session_id);
      assert.equal(ids.length, 1);
      assert(!generations.has(ids[0]), 'Each independent run must generate a fresh session');
      generations.add(ids[0]);
      assert(record.events.some(event => event.stage === 'context'));
      const terminal = record.events.at(-1);
      if (record.events.some(event => event.stage === 'check') && terminal.buggy
          && (terminal.fixed || terminal.exploration)) {
        assert.notEqual(terminal.buggy.status, 'INFRASTRUCTURE_ERROR');
        assert.notEqual((terminal.fixed ?? terminal.exploration).status, 'INFRASTRUCTURE_ERROR');
        executed.add(`${run.settings.methods[0]}/${run.settings.requirements[0]}`);
      }
      console.log(run.number, run.settings.methods[0], run.settings.requirements[0], record.events.at(-1).metrics,
        record.events.at(-1).buggy?.status, record.events.at(-1).fixed?.status ?? record.events.at(-1).exploration?.status);
    }
    if (profile === 'repeats') {
      for (const method of ['A', 'C']) for (const requirements of ['Full', 'Short']) {
        assert.equal(session.runs.filter(run => run.settings.methods[0] === method && run.settings.requirements[0] === requirements).length, 3);
        assert(executed.has(`${method}/${requirements}`), 'At least one validated artifact must reach Buggy and Fixed for each condition');
      }
    } else if (!executed.has('A/Full')) {
      // Generation failure is a legitimate method outcome, not permission to
      // retry until a valid default artifact appears. Retain it as D=0/F=UNKNOWN.
      assert.equal(records[0].events.at(-1).metrics.D, 0);
      assert.equal(records[0].events.at(-1).metrics.F, 'UNKNOWN');
      console.log('Default run recorded a generation failure; no Runner success claimed.');
    }
    await page.reload();
    await page.getByRole('heading', {name: 'Описательные результаты', exact: true}).waitFor();
    assert.equal(report.scientific_groups.length, profile === 'default' ? 1 : 4);
  }
  console.log('Actual Ollama UI default and 12 independent A/C Full/Short runs completed; no D/F success assumption.');
} finally { await browser.close(); }
