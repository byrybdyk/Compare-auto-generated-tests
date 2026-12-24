import assert from 'node:assert/strict';
import {chromium} from 'playwright';

const base = process.env.BENCHMARK_URL || 'http://127.0.0.1:18061';
const browser = await chromium.launch({channel: process.env.BENCHMARK_BROWSER || 'msedge'});
try {
  const page = await browser.newPage();
  const post = data => page.request.post(base + '/api/runs', data);
  const versions = {protocol_version: 'generation-4', prompt_version: 'universal-4',
    artifact_schema_version: 'checks-4', classification_version: 'scientific-generation-4-v2'};
  const intent = {'X-Benchmark-Intent': 'generation-4-ui-demonstration'};
  const data = {provider: 'Mock', defect: 'youtube-dl-1', budget: 120, generation_profile: 'technical',
    execution_order: versions.classification_version, methods: ['C']};
  assert.equal((await post({data})).status(), 403);
  assert.equal((await post({data: {...data, generation_profile: 'experiment'}, headers: intent})).status(), 422);

  await page.goto(base + '/?view=new');
  await page.getByText(/scientific-generation-4-v2.*universal-4.*checks-4/).waitFor();
  const pilot = page.getByRole('button', {name: 'Запустить пилот BugsInPy'});
  assert.equal(await pilot.isDisabled(), true);
  await page.getByLabel('Провайдер', {exact: true}).selectOption('Mock');
  const posting = page.waitForResponse(response => response.url().endsWith('/api/runs'));
  await pilot.click();
  const response = await posting;
  assert.equal(response.status(), 202, await response.text());
  const request = response.request().postDataJSON();
  assert.equal(request.execution_order, versions.classification_version);
  assert.deepEqual(request.methods, ['A', 'C']);
  assert.deepEqual(request.requirements, ['Full', 'Short']);
  const {session_id: id} = await response.json();
  console.log('Mock session', id);
  const sessionUrl = base + '/api/sessions/' + id;
  let session;
  const deadline = Date.now() + 510_000;
  do {
    session = await (await page.request.get(sessionUrl)).json();
    if (session.summary.completed === 4) break;
    await new Promise(resolve => setTimeout(resolve, 750));
  } while (Date.now() < deadline);
  assert.equal(session.summary.completed, 4);
  const report = await (await page.request.get(sessionUrl + '/report')).json();
  assert.deepEqual(report.scientific_groups, []);
  for (const [index, run] of report.runs.entries()) {
    const {events, settings} = run;
    const executionOrder = run.method === 'A' ? 'scientific-generation-4-v1' : versions.classification_version;
    for (const [key, version] of Object.entries({...versions, classification_version: executionOrder})) {
      assert.equal(settings.provenance[key], version, key);
    }
    assert.equal(settings.execution_order, executionOrder);
    assert.equal(settings.budget, 120);
    assert.equal(settings.generation_profile, 'technical');
    assert.equal(run.method, index < 2 ? 'A' : 'C');
    assert.equal(run.requirements, index % 2 === 0 ? 'Full' : 'Short');
    assert.equal(events.find(event => event.stage === 'context').interface.name, 'match_str');
    assert.match(events.find(event => event.stage === 'artifact_saved').code, /checks-4/);
    assert.ok(events.some(event => event.stage === 'early_recheck' && event.revision === 'buggy'));
    assert.equal(run.metrics.D, 1);
    assert.equal(run.metrics.F, 0);
    if (run.method === 'C') {
      const plan = events.find(event => event.stage === 'replay_plan');
      assert.equal(plan.version, executionOrder);
      assert.equal(plan.limit_per_property, 5);
      assert.equal(plan.selected.length, 5);
      assert.ok(plan.omitted > 0);
      assert.equal(run.metrics.F_all, 0);
      for (const phase of ['search', 'replay', 'explore']) {
        assert.ok(events.some(event => event.stage === 'phase_result' && event.phase === phase), phase);
      }
    } else {
      assert.equal(run.metrics.F_all, 0);
    }
    console.log(run.method, run.requirements, run.metrics);
  }
  assert.notEqual(report.runs[0].events.find(event => event.stage === 'context').requirements,
                  report.runs[1].events.find(event => event.stage === 'context').requirements);
  if (process.env.BENCHMARK_DEMO_ZIP) {
    const zip = page.waitForEvent('download');
    await page.getByRole('link', {name: 'Скачать ZIP сессии'}).click();
    await (await zip).saveAs(process.env.BENCHMARK_DEMO_ZIP);
  }
} finally {
  await browser.close();
}
