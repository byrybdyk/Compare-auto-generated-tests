import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {join, resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import {chromium} from 'playwright';

const base = process.env.BENCHMARK_URL || 'http://127.0.0.1:18059';
const archiveRoot = process.argv[2] || '.scratch/manual-44-offline';
const browser = await chromium.launch({channel: process.env.BENCHMARK_BROWSER || 'msedge'});
try {
  const page = await browser.newPage();
  const archives = [
    ['intervals', '26870e12c22f44aca7ee7bd4fe2c10f4'],
    ['reservations', '5cc3460270424750ad7810c4e6125d4d'],
  ];
  for (const [defect, id] of archives) {
    const saved = JSON.parse(await readFile(join(archiveRoot, id, 'metrics.json'), 'utf8'));
    const runs = ['A', 'C'].flatMap(method => ['Full', 'Short'].map(requirements =>
      saved.runs.find(run => run.method === method && run.requirements === requirements)));
    await page.goto(`${base}/?view=reports&session=${id}&run=${runs[0].id}`);
    await page.getByRole('heading', {name: 'Descriptive results', exact: true}).waitFor();
    await page.getByRole('link', {name: 'Download session ZIP', exact: true}).waitFor();
    await page.getByRole('button', {name: 'Preview Experiment Summary', exact: true}).click();
    const preview = page.frameLocator('iframe[title="Experiment Summary preview"]');
    await preview.getByRole('heading', {name: 'Experiment Summary', exact: true}).waitFor();
    for (const [metric, expected] of [
      ...['D', 'F', 'F_all'].map(name => [name, runs.map(run => run.metrics[name])]),
      ['Completed checks', runs.map(run => run.execution_counters.completed_checks)],
      ['Saved finding events', runs.map(run => run.events.filter(event =>
        ['finding', 'counterexample', 'exploration_finding'].includes(event.stage)).length)],
    ]) {
      const row = preview.locator('.matrix tr').filter({has: preview.getByText(metric, {exact: true})});
      assert.deepEqual((await row.locator('td').allTextContents()).slice(1), expected.map(String));
    }
    assert.equal(await preview.locator('svg').count(), 4);
    assert.equal(await preview.getByText('Technical demonstration. Single-defect description.').count(), 1);
    const generated = preview.locator('details').filter({has: preview.getByText('Generated Python source', {exact: true})}).first();
    await generated.locator('summary').click();
    assert.ok(await generated.locator('.keyword').first().isVisible());

    const downloading = page.waitForEvent('download');
    await page.getByRole('link', {name: 'Download standalone HTML', exact: true}).click();
    const download = await downloading;
    assert.equal(download.suggestedFilename(), 'experiment-summary.html');
    const output = resolve(archiveRoot, `${defect}-download.html`);
    await download.saveAs(output);
    const offline = await browser.newContext({offline: true});
    try {
      const file = await offline.newPage();
      await file.goto(pathToFileURL(output).href);
      assert.match(await file.title(), new RegExp(defect));
      assert.equal(await file.locator('svg').count(), 4);
      assert.ok(await file.locator('meter').count() >= 4);
      if (defect === 'reservations') {
        const card = file.locator('article').filter({hasText: 'Reviewed false positive.'});
        await file.getByText('Counterexamples · selected recorded cases', {exact: true}).first().click();
        assert.match(await card.innerText(), /47-case-sensitive-key/);
        assert.match(await card.innerText(), /"A": 1, "a": 0/);
        assert.match(await card.getByRole('row').filter({hasText: 'Fixed'}).innerText(), /FAIL.*REPRODUCED/);
      }
      await file.emulateMedia({media: 'print'});
      const pdf = await file.pdf({path: join(archiveRoot, `${defect}-download.pdf`), preferCSSPageSize: true});
      assert.equal(pdf.subarray(0, 4).toString(), '%PDF');
    } finally {
      await offline.close();
    }
    console.log(`${defect}: archive metrics, live Reports and offline HTML/PDF verified`);
  }
} finally {
  await browser.close();
}
