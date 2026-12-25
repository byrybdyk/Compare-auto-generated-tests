import type {Content, TableCell, TDocumentDefinitions} from 'pdfmake/interfaces';
import {phaseLabel, revisionLabel, seconds} from './diagnostics';
import {ru} from './labels';
import {renderPdf} from './pdf';

const metrics = ['D', 'F', 'F_all'] as const;
type Metric = typeof metrics[number];
type Phase = {revision: string; phase: string; checks: number | null; seconds: number | null;
  executed: number; skipped: number; skip_reasons: Record<string, number>};
type Run = {id: string; number: number; provider: string; model: string | null;
  order: string | null; classification_version: string | null; metrics: Partial<Record<Metric, number | 'UNKNOWN'>>;
  generation_seconds: number | null; budget: {T?: number; available_per_revision?: number};
  observation_delivery_incomplete?: boolean; phases: Phase[]; findings: Record<string, number>;
  unknown: Record<string, string[]>; unknown_evidence: Record<string, Record<string,
    {revision?: string; phase?: string; event_index: number} | null>>};
type Cell = {method: string; requirements: string; runs: Run[]};
type Finding = {number: number; cell: string; case_id: string; oracle: string | null; event_index: number;
  revision: string; phase: string; reason: string | null; input: string; initial_reproduction: string | null;
  reproduced: boolean; fixed_pass: boolean; reviewed_false_positive: boolean;
  outcomes: {revision: string; phase: string; statuses: string[]}[]};
type Evidence = {session_id: string; defect: string; interface: string | null; description: string | null;
  diff: string | null; pilot_pair: boolean; requirements: Record<string, string[]>; cells: Cell[]; sample: Finding[]};

const ink = '#132d47';
const mute = '#395369';
const blue = '#2575a0';
const teal = '#15796a';
const empty = 'Нет прогона';
const missing = 'Нет записи';
const cellName = (cell: Cell) => `${cell.method} / ${cell.requirements}`;
const heading = (text: string): Content => ({text, style: 'heading', pageBreak: 'before'});
const label = (text: string): Content => ({text, style: 'label'});
const note = (text: string): Content => ({text, style: 'note'});
const code = (text: string): Content => ({text, style: 'code', preserveLeadingSpaces: true});
const excerpt = (text: string, limit: number) => text.length > limit ? `${text.slice(0, limit)}…` : text;
const unique = <T>(entries: T[]) => [...new Set(entries)];
const reasonText = (reason: string) => ru(reason) === reason ? reason : `${ru(reason)} [${reason}]`;

function table(headers: string[], rows: TableCell[][], widths: (number | '*')[]): Content {
  return {
    layout: 'lightHorizontalLines', margin: [0, 3, 0, 10],
    table: {headerRows: 1, widths, dontBreakRows: true,
      body: [headers.map(text => ({text, bold: true, fillColor: '#e9f1f7'})), ...rows]},
  };
}

function context(data: Evidence): Content[] {
  // Keep the text of the changed lines. Their surrounding source is available in the ZIP.
  const changes = data.diff?.split('\n').filter(line => /^[+-]/.test(line) && !/^(---|\+\+\+)/.test(line)) ?? [];
  return [
    {text: 'Научный отчёт', style: 'title'},
    {text: data.defect, fontSize: 20, color: ink, margin: [0, 0, 0, 8]},
    data.session_id,
    note('Демонстрационная сессия по одному дефекту. Описательное наблюдение исключено из проверки H1/H2.'),
    label('Дефект и различия Buggy / Fixed'),
    `Публичный интерфейс  ${data.interface ?? missing}`,
    ...(data.description ? [data.description] : []),
    ...(data.pilot_pair ? [{
      text: 'Пилотная пара BugsInPy. Buggy 99036a1298 · Fixed 1cc47c6674. Контекст Buggy совпадает по SHA-256.',
      link: 'https://github.com/byrybdyk/Compare-auto-generated-tests/blob/generation-4/pilots/youtube-dl-1/manifest.json',
      style: 'note',
    }] : []),
    ...(changes.length ? [
      note('Фрагмент различий. Строки с − относятся к Buggy, строки с + относятся к Fixed.'),
      code(changes.slice(0, 11).map(line => excerpt(line, 105)).join('\n')),
      ...(changes.length > 11 || changes.some(line => line.length > 105)
        ? [note('Фрагмент сокращён. Полные исходники доступны в HTML-сводке и ZIP.')] : []),
    ] : [note(data.diff === '' ? 'В сохранённых исходниках различий нет.' : 'Сопоставимые исходники Buggy и Fixed недоступны.')]),
    label('Постановка проверки'),
    'A (LLM Only) исполняет сгенерированный набор конкретных проверок на обеих ревизиях. C (LLM + Hypothesis) ищет входы на Buggy, повторно исполняет отобранные находки на Fixed и при наличии бюджета исследует дополнительные входы.',
    'Обе ревизии используют один сгенерированный артефакт в пределах прогона. Лимит исполнения на ревизию равен T−G, где T — бюджет прогона, G — учтённое время генерации. Ранняя перепроверка выполняется внутри исходной фазы.',
    ...(['Full', 'Short'].map(variant => {
      const texts = data.requirements[variant] ?? [];
      return note(`${variant} · ${texts.length ? excerpt(texts[0].replace(/\s+/g, ' '), 170) : missing}`
        + (texts.length > 1 ? ' В ячейках есть другие сохранённые формулировки.' : ''));
    })),
  ];
}

function metricValue(cell: Cell, metric: Metric): string {
  const values = cell.runs.map(run => run.metrics[metric] ?? missing);
  if (!values.length) return empty;
  if (values.length === 1) return String(values[0]);
  return unique(values).map(value => `${value} × ${values.filter(entry => entry === value).length}`).join(' · ');
}

function outcomes(cells: Cell[]): Content[] {
  const views = cells.map(cell => {
    if (!cell.runs.length) return empty;
    const models = unique(cell.runs.map(run => [run.provider, run.model].filter(Boolean).join(' / ')));
    return excerpt(models.join(', '), 100);
  });
  const schedules = cells.map(cell => cell.runs.length
    ? excerpt(unique(cell.runs.map(run => run.order ?? run.classification_version ?? missing)).join(', '), 70)
    : empty);
  const sources = cells.map(cell => cell.runs.length
    ? String(cell.runs.reduce((sum, run) => sum + Object.values(run.findings).reduce((a, b) => a + b, 0), 0)) : empty);
  return [
    heading('Сравнение четырёх ячеек'),
    table(['Показатель', ...cells.map(cellName)], [
      ['Прогонов', ...cells.map(cell => cell.runs.length ? String(cell.runs.length) : empty)],
      ...metrics.map(metric => [metric, ...cells.map(cell => metricValue(cell, metric))]),
      ['Провайдер / модель', ...views],
      ['Расписание / версия оценки', ...schedules],
      ['Событий находок', ...sources],
    ], [113, '*', '*', '*', '*']),
    note('Метрики безразмерны. При повторениях показано число прогонов с каждым исходом. Число событий включает записи Buggy и Fixed, в том числе неподтверждённые находки.'),
    label('Интерпретация метрик'),
    'D = 1 при подтверждённом обнаружении дефекта по протоколу. Находка на Buggy должна воспроизводиться и иметь содержательный PASS на Fixed на той же проверке.',
    'F = 1 при подтверждённом падении оракула на Fixed. F = 0 требует достаточной оценки Fixed по расписанию прогона.',
    'F_all использует тот же положительный критерий, что и F. Для F_all = 0 дополнительно нужен PASS на Fixed для каждой сохранённой уникальной находки Buggy.',
    'UNKNOWN означает, что записи недостаточны для бинарного вывода. Пустая ячейка означает отсутствие прогона. Поле «Нет записи» означает, что архив не содержит данного показателя.',
  ];
}

function chart(cells: Cell[], field: 'checks' | 'seconds'): Content {
  const forCounts = field === 'checks';
  const phases = cells.map(cell => cell.runs.flatMap(run => run.phases));
  const scopes = unique(phases.flat().map(phase => `${phase.revision}/${phase.phase}`)).sort();
  const rows = scopes.map(scope => phases.map(entries => {
    const selected = entries.filter(phase => `${phase.revision}/${phase.phase}` === scope);
    const executed = selected.filter(phase => phase.executed);
    const values = executed.map(phase => phase[field]);
    return {
      present: selected.length > 0,
      skipped: selected.reduce((sum, phase) => sum + phase.skipped, 0),
      total: values.length && values.every(value => value != null)
        ? values.reduce<number>((sum, value) => sum + (value ?? 0), 0) : null,
    };
  }));
  const max = Math.max(0, ...rows.flat().map(row => row.total ?? 0));
  if (!scopes.length) return note('Нет сохранённых итогов фаз.');
  return table(['Ревизия / этап', ...cells.map(cellName)], rows.map((row, i) => {
    const [revision, phase] = scopes[i].split('/');
    return [`${revisionLabel(revision)}\n${phaseLabel(phase)}`, ...row.map(({present, total, skipped}, column): TableCell => {
      if (!cells[column].runs.length) return {text: empty, color: mute, fontSize: 9};
      const value = total == null ? (skipped ? 'Пропуск' : missing) : forCounts ? String(total) : total.toFixed(3);
      return {
        fontSize: 9, stack: [
          {text: present ? value : '—', color: total == null ? mute : ink, margin: [0, 0, 0, 2]},
          ...(total == null ? [] : [{canvas: [
            {type: 'rect' as const, x: 0, y: 0, w: 69, h: 5, color: '#edf2f6'},
            {type: 'rect' as const, x: 0, y: 0, w: max > 0 ? 69 * total / max : 0, h: 5, color: forCounts ? blue : teal},
          ]}]),
          ...(skipped && total != null ? [{text: `пропуск × ${skipped}`, color: mute}] : []),
        ],
      };
    })];
  }), [126, '*', '*', '*', '*']);
}

function phases(cells: Cell[]): Content[] {
  return [
    heading('Количество проверок по фазам'),
    note('Рис. 1. Завершённые проверки, шт. Единая шкала длины полосы по всем ячейкам. Подпись над полосой показывает точное число.'),
    chart(cells, 'checks'),
    note('Суммы по записанным результатам фаз. Отдельные запуски Recheck учитываются в своей фазе. Вызовы с незавершённым результатом и недоставленные события не восстанавливаются. «—» означает отсутствие записи по этой фазе.'),
    heading('Время по фазам'),
    note('Рис. 2. Суммарная записанная длительность исполнения, с. Единая шкала длины полосы. Подписи округлены до тысячных долей секунды.'),
    chart(cells, 'seconds'),
    note('Ранний Recheck может входить в длительность родительской фазы. Нулевое число и отсутствие измерения различаются.'),
    label('Бюджет и время генерации'),
    ...cells.map(cell => {
      const amounts = cell.runs.slice(0, 2).map(run =>
        `№${run.number} · T ${seconds(run.budget.T)} · G ${seconds(run.generation_seconds)} · T−G ${seconds(run.budget.available_per_revision)}`);
      return note(`${cellName(cell)} · ${amounts.join(' / ') || empty}${cell.runs.length > 2 ? ' · остальные прогоны в Reports' : ''}`);
    }),
  ];
}

function cases(sample: Finding[]): Content[] {
  const auditUrl = 'https://github.com/byrybdyk/Compare-auto-generated-tests/blob/generation-4/docs/generation-4-manual-scientific.md#результаты-ручных-прогонов-44';
  return [
    heading('Контрпримеры и качество оракулов'),
    note('Выборка типизированных входов из HTML-сводки. Индекс события и номер прогона позволяют найти исходную запись в ZIP.'),
    ...(!sample.length ? ['В выборке нет типизированных записей о находках.'] : []),
    ...sample.flatMap(item => {
      const outcomes = unique(item.outcomes.map(outcome =>
        `${revisionLabel(outcome.revision)} / ${phaseLabel(outcome.phase.toLowerCase())} ${outcome.statuses.join(', ')}`));
      const verdict = item.reproduced ? 'Сбой воспроизведён на той же ревизии.' : 'Находка не подтверждена перепроверкой.';
      return [
        label(`${item.case_id} · ${item.cell}`),
        note(`Прогон №${item.number} · событие ${item.event_index} · ${revisionLabel(item.revision)} / ${phaseLabel(item.phase)}`),
        `Оракул ${item.oracle ?? missing} · ${item.reason ?? missing} · при обнаружении ${item.initial_reproduction ?? missing}.`,
        code(excerpt(item.input, 650)),
        ...(item.input.length > 650 ? [note('Вход сокращён. Полный типизированный вход сохранён в событии ZIP.')] : []),
        note(excerpt(outcomes.join(' · ') || 'Нет записи об исходах исполнения.', 270)),
        ...(item.reviewed_false_positive ? [
          'Проверенное ложное срабатывание. Оракул ожидает A = 2. Ручной аудит установил результат Fixed {"A": 1, "a": 0}. Fixed FAIL и REPRODUCED отражают воспроизводимость ошибочного ожидания. Архивные D/F/F_all сохранены.',
          {text: 'Ручной аудит #44', link: auditUrl, style: 'note'},
        ] : [note(`${verdict} Экспертная проверка оракула не зафиксирована.`)]),
      ];
    }),
  ];
}

function limitations(cells: Cell[]): Content[] {
  const runs = cells.flatMap(cell => cell.runs);
  const unknown = cells.flatMap(cell => cell.runs.flatMap(run => metrics.flatMap(metric => {
    if (run.metrics[metric] !== 'UNKNOWN') return [];
    const recorded = run.unknown[metric] ?? [];
    const reasons = recorded.slice(0, 4).map(reason => {
      const event = run.unknown_evidence[metric]?.[reason];
      return `${reasonText(reason)}${event ? ` · событие ${event.event_index}` : ' · нет связанного события'}`;
    });
    return [`${cellName(cell)} · №${run.number} · ${metric} = UNKNOWN · ${reasons.join(' / ') || missing}`
      + (recorded.length > reasons.length ? ' · остальные причины в Reports' : '')];
  })));
  const skips = cells.flatMap(cell => cell.runs.flatMap(run => run.phases.filter(phase => phase.skipped).map(phase =>
    `${cellName(cell)} · №${run.number} · ${revisionLabel(phase.revision)} / ${phaseLabel(phase.phase)} · `
    + Object.entries(phase.skip_reasons).map(([reason, count]) => `NOT_RUN · ${reasonText(reason)} × ${count}`).join(' / '))));
  return [
    heading('Неопределённость и ограничения'),
    label('Причины UNKNOWN'),
    ...(unknown.length ? unknown.slice(0, 6).map(note) : ['В сохранённых метриках нет значений UNKNOWN.']),
    ...(unknown.length > 6 ? [note('Остальные причины приведены в Reports и metrics.json.')] : []),
    label('Пропуски фаз'),
    ...(skips.length ? skips.slice(0, 5).map(text => note(excerpt(text, 220))) : ['В журналах нет явных записей о пропуске фаз.']),
    ...(skips.length > 5 ? [note('Остальные записи о пропусках приведены в ZIP.')] : []),
    label('Область вывода'),
    'Демонстрация описывает выбранную сессию. Генерация, отбор входов, доступный бюджет, Replay и доставка событий ограничивают охват. Успех проверки зависит от корректности сгенерированного оракула. Выборка контрпримеров иллюстративна.',
    ...(runs.some(run => run.observation_delivery_incomplete) ? [note('В сессии есть прогоны с неполной доставкой первичных событий.')] : []),
    label('Как сверить данные'),
    'Reports показывает те же метрики и диагностику. ZIP сессии содержит metrics.json с пересчётом и runs/<id>/events.json с первичными событиями. Индекс начинается с нуля. Для сверки графиков используйте записи phase_result и phase_skipped. Исходный артефакт находится в записи artifact_saved.',
    ...runs.slice(0, 7).map(run => note(`№${run.number} · ${run.id}`)),
    ...(runs.length > 7 ? [note('Полный список прогонов сохранён в ZIP, session.json.')] : []),
  ];
}

export async function buildScientificPdf(sessionId: string, signal: AbortSignal): Promise<Blob> {
  const response = await fetch(`/api/sessions/${encodeURIComponent(sessionId)}/experiment-summary?format=pdf-data`, {signal});
  if (!response.ok) throw new Error('Не удалось получить данные научного отчёта.');
  const data: Evidence = await response.json();
  const document: TDocumentDefinitions = {
    info: {title: `Научный отчёт · ${data.defect}`, subject: data.session_id},
    pageSize: 'A4',
    pageMargins: [40, 43, 40, 43],
    defaultStyle: {fontSize: 10, lineHeight: 1.17, margin: [0, 0, 0, 6], color: ink},
    styles: {
      title: {fontSize: 32, bold: true, color: ink, margin: [0, 12, 0, 6]},
      heading: {fontSize: 22, bold: true, color: ink, margin: [0, 0, 0, 9]},
      label: {fontSize: 12, bold: true, color: ink, margin: [0, 10, 0, 3]},
      note: {fontSize: 9, color: mute, margin: [0, 0, 0, 4]},
      code: {fontSize: 9, color: '#193d5e', margin: [0, 2, 0, 6]},
    },
    footer: (page, total) => ({columns: [
      {text: `GENERATION-4  /  ${data.defect}`, style: 'note'},
      {text: `${page} / ${total}`, style: 'note', alignment: 'right'},
    ], margin: [40, 8, 40, 0]}),
    content: [...context(data), ...outcomes(data.cells), ...phases(data.cells), ...cases(data.sample), ...limitations(data.cells)],
  };
  return renderPdf(document);
}
