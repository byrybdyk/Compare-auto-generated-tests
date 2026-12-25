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
  await page.goto(`${base}/?view=new`);
  assert.equal(await page.locator('html').getAttribute('lang'), 'ru');
  for (const [label, expected] of [
    ['Провайдер', 'Codex'], ['Начальное значение (seed)', '86'], ['Порядок очереди', 'sequential'],
    ['Профиль генерации', 'technical'], ['Метод', 'Both'], ['Бюджет прогона T (секунды)', '120'],
    ['Независимые прогоны', '1'], ['Требования', 'Both'],
  ]) {
    assert.equal(await page.getByLabel(label, {exact: true}).inputValue(), expected);
  }
  const archives = [
    ['intervals', '26870e12c22f44aca7ee7bd4fe2c10f4'],
    ['reservations', '5cc3460270424750ad7810c4e6125d4d'],
  ];
  for (const [defect, id] of archives) {
    const saved = JSON.parse(await readFile(join(archiveRoot, id, 'metrics.json'), 'utf8'));
    const runs = ['A', 'C'].flatMap(method => ['Full', 'Short'].map(requirements =>
      saved.runs.find(run => run.method === method && run.requirements === requirements)));
    await page.goto(`${base}/?view=reports&session=${id}&run=${runs[0].id}`);
    await page.getByRole('heading', {name: 'Описательные результаты', exact: true}).waitFor();
    await page.getByRole('link', {name: 'Скачать ZIP сессии', exact: true}).waitFor();
    await page.getByRole('button', {name: 'Просмотреть сводку эксперимента', exact: true}).click();
    const preview = page.frameLocator('iframe[title="Предпросмотр сводки эксперимента"]');
    await preview.getByRole('heading', {name: 'Сводка эксперимента', exact: true}).waitFor();
    for (const [metric, expected] of [
      ...['D', 'F', 'F_all'].map(name => [name, runs.map(run => run.metrics[name])]),
      ['Завершённые проверки', runs.map(run => run.execution_counters.completed_checks)],
      ['Сохранённые находки', runs.map(run => run.events.filter(event =>
        ['finding', 'counterexample', 'exploration_finding'].includes(event.stage)).length)],
    ]) {
      const row = preview.locator('.matrix tr').filter({has: preview.getByText(metric, {exact: true})});
      assert.deepEqual((await row.locator('td').allTextContents()).slice(1), expected.map(String));
    }
    assert.equal(await preview.locator('svg').count(), 4);
    assert.equal(await preview.getByText('Техническая демонстрация. Сводка по одному дефекту.').count(), 1);
    const scientificEvidence = await (await page.request.get(
      `${base}/api/sessions/${id}/experiment-summary?format=pdf-data`)).json();
    assert.deepEqual(scientificEvidence.cells.map(cell => [cell.method, cell.requirements, ...cell.runs.map(run => run.metrics)]),
      runs.map(run => [run.method, run.requirements, run.metrics]));
    if (defect === 'reservations') {
      const reviewed = scientificEvidence.sample.find(item => item.case_id === '47-case-sensitive-key');
      assert.equal(reviewed.reviewed_false_positive, true);
      assert.ok(reviewed.outcomes.some(outcome =>
        outcome.revision === 'fixed' && outcome.statuses.includes('REPRODUCED')));
    }
    const scientificDownload = page.waitForEvent('download', {timeout: 60000});
    await page.getByRole('button', {name: 'Скачать научный PDF', exact: true}).click();
    const scientificPath = join(archiveRoot, `${defect}-scientific.pdf`);
    await (await scientificDownload).saveAs(scientificPath);
    const scientificPdf = await readFile(scientificPath);
    assert.equal(scientificPdf.subarray(0, 4).toString(), '%PDF');
    const pageCount = (scientificPdf.toString('latin1').match(/\/Type \/Page\b/g) ?? []).length;
    assert.ok(pageCount >= 4 && pageCount <= 6, `Scientific PDF has ${pageCount} pages`);
    const generated = preview.locator('details').filter({has: preview.getByText('Сгенерированный код Python', {exact: true})}).first();
    await generated.locator('summary').click();
    assert.ok(await generated.locator('.keyword').first().isVisible());

    if (defect === 'intervals') {
      const evidence = await (await page.request.get(`${base}/api/sessions/${id}/pdf-evidence`)).json();
      assert.equal(evidence.runs.length, 4);
      for (const run of evidence.runs) {
        const archived = runs.find(row => row.id === run.id);
        const request = archived.events.find(event => event.event?.type === 'request').event;
        assert.equal(run.prompts[0].prompt, request.payload.requirements);
        assert.deepEqual(run.metrics, archived.metrics);
        assert.equal(run.generation_seconds, archived.generation_seconds);
        assert.ok(run.phase_times.some(phase => phase.measurements.observation_transfer_seconds?.seconds > 0));
      }
      const pdfPage = await browser.newPage();
      await pdfPage.route('**/pdf-evidence', route => route.fulfill({json: evidence}));
      await pdfPage.goto(`${base}/?view=reports&session=${id}&run=${runs[0].id}`);
      await pdfPage.getByRole('button', {name: 'Просмотреть PDF', exact: true}).click();
      const pdfFrame = pdfPage.locator('iframe[title="Просмотр PDF-отчёта"]');
      await pdfFrame.waitFor({timeout: 60000});
      assert.equal(await pdfFrame.evaluate(async frame => (await fetch(frame.src)).headers.get('Content-Type')),
        'application/pdf');
      const pdfDownloading = pdfPage.waitForEvent('download', {timeout: 60000});
      await pdfPage.getByRole('button', {name: 'Скачать PDF', exact: true}).click();
      const pdfDownload = await pdfDownloading;
      const pdfPath = join(archiveRoot, 'intervals-session.pdf');
      await pdfDownload.saveAs(pdfPath);
      assert.equal((await readFile(pdfPath)).subarray(0, 4).toString(), '%PDF');
      await pdfPage.close();
    }

    const downloading = page.waitForEvent('download');
    await page.getByRole('link', {name: 'Скачать автономный HTML', exact: true}).click();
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
        const card = file.locator('article').filter({hasText: 'Проверенное ложное срабатывание.'});
        await file.getByText('Контрпримеры · выборка сохранённых случаев', {exact: true}).first().click();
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
