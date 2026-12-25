import pdfMake from 'pdfmake/build/pdfmake';
import embeddedFonts from 'pdfmake/build/vfs_fonts';
import type {Content, TDocumentDefinitions} from 'pdfmake/interfaces';
import {diagnosticEvidenceText, executionDiagnosticRows, phaseLabel, revisionLabel, seconds, type PropertyStats} from './diagnostics';
import type {Run} from './report';
import {ru} from './labels';

type EvidenceRun = Run & {
  quota: {interruptions: number; wait_seconds: number};
  prompts: {prompt?: string; context?: string; version?: string; count: number}[];
  transport: {event: string; route?: string; status?: number; reason?: string; count: number}[];
  phase_times: {revision: string; phase: string; count: number;
    measurements: Record<string, {seconds: number; count: number}>}[];
  check_sample: {revision: string; phase: string; id?: string; input?: unknown; status?: string; reason?: string}[];
};

const missing = 'Нет записи';
const value = (item: unknown) => item == null ? missing : String(item);
const timingNames: Record<string, string> = {
  observation_journal_seconds: 'Запись журнала', observation_transfer_seconds: 'Доставка событий',
  container_create_seconds: 'Создание контейнера', process_seconds: 'Выполнение процесса',
  cleanup_seconds: 'Очистка контейнера',
};
const counters: Record<string, string> = {
  generated_cases: 'Сгенерированные случаи', generated_properties: 'Сгенерированные свойства',
  completed_checks: 'Завершённые проверки', started_checks: 'Начатые проверки', examples: 'Примеры',
  unique_inputs: 'Уникальные входы по этапам', precondition_skips: 'Пропуски по предусловию',
  technical_errors: 'Технические ошибки', unfinished_checks: 'Незавершённые проверки',
  passes: 'Пройдено', failures: 'Не пройдено', counterexamples: 'Контрпримеры', valid_cases: 'Допустимые случаи',
  saved: 'Сохранено', selected: 'Отобрано', completed: 'Завершено', omitted: 'Пропущено',
  finding_properties: 'Свойства с находками', replay_properties: 'Свойства с повторным исполнением',
  exploration_properties: 'Свойства в исследовании', exploration_checks: 'Проверки в исследовании',
};
const code = (text?: string | null): Content => ({text: text ?? missing, fontSize: 8, preserveLeadingSpaces: true,
  margin: [0, 3, 0, 5], color: '#25394d'});
const label = (text: string): Content => ({text, style: 'subheading'});
function table(headers: string[], rows: string[][], diagnosticRows = false): Content {
  if (!rows.length) return missing;
  return {layout: 'lightHorizontalLines', margin: [0, 2, 0, 5], table: {
    headerRows: 1, widths: diagnosticRows ? [120, '*'] : headers.map(() => '*'),
    dontBreakRows: diagnosticRows, body: [
      headers.map(text => ({text, bold: true, fillColor: '#e8eef5'})), ...rows,
    ],
  }};
}

function propertyRow([name, stats]: [string, PropertyStats]) {
  return [name, ...[stats.examples, stats.started, stats.PASS, stats.FAIL, stats.PRECONDITION_SKIPPED,
    stats.counterexamples].map(value), ru(stats.reason)];
}

function runContent(run: EvidenceRun): Content[] {
  const phaseRows = run.phases.map(phase => [
    revisionLabel(phase.revision), phaseLabel(phase.phase), String(phase.count), seconds(phase.duration),
    ru(phase.result.status) + (phase.result.stop_reason ? ' · ' + ru(phase.result.stop_reason) : ''),
  ]);
  const generation = run.generation_seconds;
  const budget = run.settings?.budget;
  const executionBudget = run.execution_budget?.available_per_revision
    ?? (budget != null && generation != null ? Math.max(0, budget - generation) : null);
  const metrics = ['D', 'F', 'F_all'] as const;
  const content: Content[] = [
    {text: `Прогон ${run.number} · ${run.method} / ${ru(run.requirements)}`, style: 'heading', pageBreak: 'before'},
    `${run.id} · ${run.defect} · ${run.provider} · ${value(run.model)} · ${ru(run.status)}`,
    `Протокол ${value(run.protocol_version)} · профиль ${ru(run.settings?.generation_profile)}`,
    label('Метрики и время'),
    table(['Метрика', 'Значение', 'Причины неопределённости'],
      metrics.map(metric => [metric, typeof run.metrics[metric] === 'number' ? value(run.metrics[metric])
        : ru(run.metrics[metric]), run.unknown_reasons?.[metric]?.map(ru).join(', ') || '—'])),
    `Бюджет T: ${seconds(budget)} · Генерация G: ${seconds(generation)} · T−G на ревизию: ${seconds(executionBudget)}`,
    `Измеренное исполнение: ${seconds(run.phase_seconds)} · Время прогона: ${seconds(run.elapsed_seconds)}`,
    ...(run.reason ? [`Причина остановки: ${ru(run.reason)}`] : []),
    table(['Ревизия', 'Этап', 'Записей', 'Время', 'Итог'], phaseRows),
    label('Попытки генерации, транспорт и ожидание квоты'),
    `Прерываний по квоте: ${value(run.quota.interruptions)} · Ожидание квоты: ${seconds(run.quota.wait_seconds)}`,
    ...(run.observation_delivery_incomplete ? ['Доставка первичных событий неполная.'] : []),
    table(['Попытка', 'Время', 'Суммарное G', 'Итог'], (run.generation_attempts ?? []).map(attempt =>
      [value(attempt.attempt), seconds(attempt.elapsed_seconds), seconds(attempt.cumulative_seconds),
        [attempt.reason, attempt.recovery].filter(Boolean).map(ru).join(' · ') || missing])),
    table(['Событие', 'Маршрут', 'HTTP / причина', 'Число'], run.transport.map(entry =>
      [ru(entry.event), value(entry.route), [entry.status, entry.reason && ru(entry.reason)].filter(Boolean).join(' · ') || missing,
        value(entry.count)])),
    table(['Ревизия и этап', 'Измерение', 'Сумма', 'Заполнено'], run.phase_times.flatMap(item =>
      Object.entries(item.measurements).map(([field, measurement]) =>
        [`${revisionLabel(item.revision)} / ${phaseLabel(item.phase)}`, timingNames[field] ?? field,
          seconds(measurement.seconds), `${measurement.count} / ${item.count}`]))),
    label('Результаты проверок'),
    table(['Показатель', 'Значение'], Object.entries(run.execution_counters ?? {})
      .filter(([key]) => !run.execution_diagnostics || !['unique_inputs', 'repeat_inputs', 'input_observations'].includes(key))
      .map(([key, count]) =>
      [counters[key] ?? key, value(count)])),
    table(['Ревизия / этап', 'Случай', 'Вход', 'Результат'], run.check_sample.map(item =>
      [`${revisionLabel(item.revision)} / ${phaseLabel(item.phase)}`, value(item.id),
        JSON.stringify(item.input) ?? missing, [ru(item.status), item.reason && ru(item.reason)].filter(Boolean).join(' · ')])),
    ...(run.check_sample.length ? ['В таблице показаны до 30 сохранённых результатов отдельных проверок.'] : []),
    label('Перепроверка и повторное исполнение'),
    ...(run.execution_diagnostics ? [
      table(['Этап', 'Записанные свидетельства'], executionDiagnosticRows(run.execution_diagnostics, true), true),
      ...run.execution_diagnostics.evidence.map(entry => diagnosticEvidenceText(entry)
        + (entry.event_index == null ? ' · Нет связанной записи' : ` · Событие ${entry.event_index}`)),
    ] : [
      table(['Перепроверка', 'Число'], Object.entries(run.rechecks).map(([key, count]) =>
        [key.split(' / ').map(ru).join(' / '), value(count)])),
      table(['Показатель повторного исполнения', 'Значение'], Object.entries(run.replay_coverage ?? {})
        .map(([key, count]) => [counters[key] ?? key, value(count)])),
      ...(run.evidence.completed?.replay_counts ? [
        `Записанное повторное исполнение на Fixed: ${run.evidence.completed.replay_counts.completed} / ${run.evidence.completed.replay_counts.recorded}.`,
      ] : []),
    ]),
    ...run.failing_inputs.map(item => code(`${revisionLabel(item.revision)} / ${value(item.caseId)}\n${JSON.stringify(item.input, null, 2)}`)),
    label('Проверка свойств Hypothesis'),
  ];
  const properties = run.phases.filter(phase => Object.keys(phase.result.properties ?? {}).length);
  if (!properties.length) content.push(run.method === 'A' ? 'Для метода A свойства Hypothesis не применяются.' : missing);
  for (const phase of properties) {
    content.push(`${revisionLabel(phase.revision)} / ${phaseLabel(phase.phase)}`,
      table(['Свойство', 'Примеры', 'Начато', 'Успех', 'Сбой', 'Пропуск', 'Находки', 'Причина'],
        Object.entries(phase.result.properties ?? {}).map(propertyRow)));
  }
  content.push(label('Требования'), code(run.evidence.context?.requirements), label('Промпты из сохранённых запросов'));
  if (!run.prompts.length) content.push(missing);
  run.prompts.forEach((prompt, index) => {
    content.push(`Промпт ${index + 1} · версия ${value(prompt.version)} · записей запроса: ${prompt.count}`,
      code(prompt.prompt), label('Контекст запроса'), code(prompt.context));
  });
  content.push(label('Код сгенерированных тестов'), code(run.evidence.artifact_saved?.code));
  return content;
}

export async function buildSessionPdf(sessionId: string, signal: AbortSignal): Promise<Blob> {
  const response = await fetch(`/api/sessions/${encodeURIComponent(sessionId)}/pdf-evidence`, {signal});
  if (!response.ok) throw new Error('Не удалось получить данные отчёта.');
  const report: {session_id: string; captured_at: number; intermediate: boolean; runs: EvidenceRun[]} = await response.json();
  const metrics = (run: EvidenceRun, key: 'D' | 'F' | 'F_all') => typeof run.metrics[key] === 'number'
    ? value(run.metrics[key]) : ru(run.metrics[key]);
  const document: TDocumentDefinitions = {
    info: {title: 'Отчёт об эксперименте', subject: report.session_id},
    pageMargins: [38, 42, 38, 42],
    defaultStyle: {fontSize: 10, lineHeight: 1.15},
    styles: {title: {fontSize: 25, bold: true, color: '#132d47', margin: [0, 0, 0, 12]},
      heading: {fontSize: 18, bold: true, color: '#132d47', margin: [0, 0, 0, 7]},
      subheading: {fontSize: 12, bold: true, color: '#132d47', margin: [0, 9, 0, 2]}},
    footer: (page, total) => ({text: `${page} / ${total}`, alignment: 'right', margin: [0, 8, 38, 0]}),
    content: [
      {text: 'Отчёт об эксперименте', style: 'title'},
      report.session_id,
      `Снимок данных: ${new Date(report.captured_at * 1000).toLocaleString('ru-RU')}`,
      `Состояние: ${report.intermediate ? 'промежуточные данные' : 'сессия завершена'}`,
      label('Сводка прогонов'),
      table(['Прогон', 'Метод', 'Требования', 'D', 'F', 'F_all'], report.runs.map(run =>
        [value(run.number), run.method, ru(run.requirements), metrics(run, 'D'), metrics(run, 'F'), metrics(run, 'F_all')])),
      label('Исследовательские гипотезы H1 и H2'),
      'H1 сравнивает A и C на полных требованиях. Пороги протокола — преимущество C по D не менее 10 процентных пунктов при F не выше 5%.',
      'H2 сравнивает полные и краткие требования для A. Порог преимущества полных требований по D составляет 5 процентных пунктов.',
      'Проверка H1 и H2 проводится по корпусу на основе парного анализа по протоколу #32. В этом отчёте приведены данные одной сессии и результаты исполнения свойств Hypothesis.',
      ...report.runs.flatMap(runContent),
    ],
  };
  return renderPdf(document);
}

export function renderPdf(document: TDocumentDefinitions): Promise<Blob> {
  const pdf = pdfMake.createPdf(document, undefined, undefined, embeddedFonts as unknown as Record<string, string>);
  return new Promise(resolve => pdf.getBlob(resolve));
}
