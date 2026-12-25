import {useEffect, useState} from 'react';
import {ru} from './labels';

export type PropertyStats = {id?: string; examples?: number; unique_inputs?: number; reason?: string;
  started?: number; PASS?: number; FAIL?: number; PRECONDITION_SKIPPED?: number; counterexamples?: number};
export type PhaseResult = {status?: string; stop_reason?: string; duration?: number; completed_checks?: number;
  counters?: Record<string, number>; properties?: Record<string, PropertyStats>;
  observation_delivery_incomplete?: boolean; runner_observations?: number; delivered_observations?: number};
export type DiagnosticEvent = {stage: string; at?: string; revision?: string; phase?: string; budget?: number;
  provider?: string; settings?: {generation_profile?: string; execution_order?: string}; event?: {type: string};
  generation_seconds?: number; generation_budget?: number; attempt?: number; reason?: string; delivery_id?: string;
  result?: PhaseResult; metrics?: Outcomes; outcomes?: Outcomes; observation_delivery_incomplete?: boolean;
  unknown_reasons?: Record<string, string[]>; replay_coverage?: Record<string, number | null>};
type Outcomes = {D: number | string; F: number | string; F_all?: number | string};
type DiagnosticScope = {revision?: string | null; phase?: string | null};
export type ExecutionDiagnostics = {
  metrics: Outcomes;
  rechecks: (DiagnosticScope & {early: number; late: number; REPRODUCED: number; UNSTABLE: number;
    NOT_RECHECKED: number; not_attempted: number; unlinked_markers: number})[];
  replay: {saved: number; planned: number | null; completed: number | null; omitted: number | null;
    attempted: number | null; incomplete: number | null; not_attempted: number | null} | null;
  exploration: {status: string | null; reason: string | null; completed_checks: number | null;
    observed_calls: number | null; observed_findings: number | null} | null;
  typed_calls: (DiagnosticScope & {operation: string; observed_calls: number; inputs_recorded: number;
    unique_inputs: number; repeat_calls: number})[];
  unknown: Record<string, string[]>;
  unknown_evidence: Record<string, Record<string, (DiagnosticScope & {event_index: number}) | null>>;
  evidence: (DiagnosticScope & {reason: string; event_index: number | null; details: Record<string, unknown>})[];
  incomplete: boolean;
};

export const seconds = (value?: number | null) => value == null ? 'Нет записи' : `${value.toFixed(3)} с`;
export const revisionLabel = (revision?: string) => revision === 'buggy' ? 'Buggy' : revision === 'fixed' ? 'Fixed' : 'Ревизия неизвестна';
const phaseLabels: Record<string, string> = {search: 'Поиск', evaluate: 'Проверка', recheck: 'Перепроверка',
  replay: 'Повторное исполнение', explore: 'Исследование', explore_recheck: 'Перепроверка находки исследования'};
export const phaseLabel = (phase?: string) => phaseLabels[phase ?? ''] ?? phase ?? 'Исполнение';

const diagnosticValue = (value: string | number | null) => value == null ? '—' : String(value);
const scopeLabel = ({revision, phase}: DiagnosticScope) =>
  [revision && revisionLabel(revision), phase === 'generation' ? 'Генерация' : phase && phaseLabel(phase)]
    .filter(Boolean).join(' / ') || 'Прогон';

export function executionDiagnosticRows(summary: ExecutionDiagnostics, includeEvidencePositions = false) {
  const {replay, exploration, rechecks, typed_calls} = summary;
  const rows: [string, string][] = [];
  for (const row of rechecks) rows.push([scopeLabel(row),
    `Перепроверки · ранние ${row.early}, поздние ${row.late}, воспроизведено ${row.REPRODUCED}, нестабильно ${row.UNSTABLE}, `
    + `без вердикта ${row.NOT_RECHECKED}, без запуска ${row.not_attempted}, без связи с попыткой ${row.unlinked_markers}`]);
  if (replay) rows.push(['Fixed / Replay',
    `Завершено ${diagnosticValue(replay.completed)} / ${diagnosticValue(replay.planned)} запланированных; `
    + `попыток ${diagnosticValue(replay.attempted)}, прервано ${diagnosticValue(replay.incomplete)}, `
    + `без запуска ${diagnosticValue(replay.not_attempted)}, вне плана ${diagnosticValue(replay.omitted)} из ${replay.saved} находок`]);
  if (exploration) rows.push(['Fixed / Exploration',
    `${exploration.status ? ru(exploration.status) : 'Нет записи'}${exploration.reason ? ` · ${ru(exploration.reason)}` : ''} · `
    + `проверок ${diagnosticValue(exploration.completed_checks)}, вызовов ${diagnosticValue(exploration.observed_calls)}, `
    + `находок ${diagnosticValue(exploration.observed_findings)}`]);
  const operations: Record<string, string> = {early_recheck: ' / ранняя перепроверка', late_recheck: ' / поздняя перепроверка'};
  for (const row of typed_calls) rows.push([scopeLabel(row) + (operations[row.operation] ?? ''),
    `Уникальных входов ${row.unique_inputs}, повторных вызовов ${row.repeat_calls}, `
    + `вызовов с входом ${row.inputs_recorded} / ${row.observed_calls} наблюдавшихся`]);
  for (const [metric, reasons] of Object.entries(summary.unknown)) rows.push([`${metric} · UNKNOWN`,
    reasons.map(reason => {
      const label = reason === 'INSUFFICIENT_EVIDENCE' ? 'Недостаточно сохранённых свидетельств' : ru(reason);
      const evidence = summary.unknown_evidence[metric]?.[reason];
      return includeEvidencePositions
        ? `${label} · ${evidence ? `${scopeLabel(evidence)} · событие ${evidence.event_index}` : 'Нет связанной записи'}`
        : label;
    }).join(' · ')]);
  if (summary.incomplete) rows.push(['Полнота свидетельств', 'Счётчики ограничены сохранёнными первичными событиями']);
  return rows;
}

export const diagnosticEvidenceText = (entry: ExecutionDiagnostics['evidence'][number]) =>
  [scopeLabel(entry), ru(entry.reason), ...Object.entries(entry.details).map(([field, value]) =>
    `${field}=${typeof value === 'string' ? value : JSON.stringify(value)}`)].join(' · ');

export function ExecutionEvidence({summary, runId}: {summary?: ExecutionDiagnostics | null; runId: string}) {
  if (!summary) return null;
  const link = (index: number) => <a target="_blank" rel="noopener"
    href={`/api/runs/${encodeURIComponent(runId)}/evidence/${index}`}>Событие {index}</a>;
  return <section aria-label="Сверка диагностических счётчиков">
    <h3>Сверка диагностических счётчиков</h3>
    <table><tbody>{executionDiagnosticRows(summary).map(([label, row], index) =>
      <tr key={index}><th scope="row">{label}</th><td>{row}</td></tr>)}</tbody></table>
    {summary.evidence.length > 0 && <ul>{summary.evidence.map(entry =>
      <li key={JSON.stringify([entry.phase, entry.revision, entry.reason])}>
        {diagnosticEvidenceText(entry)}
        {entry.event_index != null ? <> · {link(entry.event_index)}</>
          : ' · Нет связанной записи'}
      </li>)}</ul>}
    {Object.entries(summary.unknown_evidence).flatMap(([metric, reasons]) => Object.entries(reasons).map(([reason, evidence]) =>
      <p key={`${metric}/${reason}`}>{metric} · {ru(reason)} · {evidence
        ? <>{scopeLabel(evidence)} · {link(evidence.event_index)}</>
        : 'Нет связанной записи'}</p>))}
  </section>;
}

export function RunMode({provider, profile, historical}: {provider?: string; profile?: string; historical?: boolean}) {
  if (provider === 'Mock') return <p>Режим · Mock (технический)</p>;
  if (historical || profile === 'technical') return <p>Технический прогон вне научной выборки.</p>;
  if (profile === 'pilot') return <p>Пилотный прогон вне научной выборки.</p>;
  return <p>{profile === 'experiment' ? 'Профиль эксперимента' : 'Исторический прогон · профиль неизвестен'}</p>;
}

export function PropertyTable({rows}: {rows: [string, PropertyStats][]}) {
  if (!rows.length) return null;
  return <table aria-label="Свойства Hypothesis"><thead><tr>{['Свойство', 'Примеры', 'Уникальные входы', 'Начато',
    'PASS', 'FAIL', 'Пропущено', 'Контрпримеры', 'Причина остановки'].map(label => <th key={label}>{label}</th>)}</tr></thead>
    <tbody>{rows.map(([id, stats]) => <tr key={id}><th>{id}</th>
      {[stats.examples, stats.unique_inputs, stats.started, stats.PASS, stats.FAIL, stats.PRECONDITION_SKIPPED,
        stats.counterexamples, stats.reason].map((value, index) => <td key={index}>{value ?? '—'}</td>)}
    </tr>)}</tbody>
  </table>;
}

export function OutcomeEvidence({metrics, incomplete, blockers}: {metrics: Outcomes; incomplete?: boolean; blockers: string[]}) {
  return <div>
    <p>Записанный результат · D {metrics.D} / F {metrics.F}{metrics.F_all != null && <> / F_all {metrics.F_all}</>}</p>
    {incomplete && <p role="status">Доставка первичных событий неполная</p>}
    {(metrics.D === 'UNKNOWN' || metrics.F === 'UNKNOWN' || metrics.F_all === 'UNKNOWN') &&
      <p>Не определено · {[...new Set(blockers)].filter(Boolean).map(ru).join(' · ') || 'Итог не определён по сохранённым данным'}</p>}
  </div>;
}

export function ReplayCoverage({coverage}: {coverage?: Record<string, number | null>}) {
  if (!coverage) return null;
  return <dl className="report-timing">
    <div><dt>Повторное исполнение</dt><dd>{coverage.completed ?? '—'} / {coverage.selected ?? '—'} запланировано
      {' · '}{coverage.completed ?? '—'} / {coverage.saved} сохранено</dd></div>
    <div><dt>Пропущенные находки</dt><dd>{coverage.omitted ?? '—'}</dd></div>
    <div><dt>Охват свойств повторным исполнением</dt><dd>{coverage.replay_properties} / {coverage.finding_properties}</dd></div>
    <div><dt>Исследование</dt><dd>{coverage.exploration_checks} проверок / {coverage.exploration_properties} свойств</dd></div>
  </dl>;
}

export function LiveDiagnostics({events, queueStatus, summary, runId}: {
  events: (DiagnosticEvent & {property?: PropertyStats})[];
  queueStatus?: string; summary?: ExecutionDiagnostics | null; runId: string;
}) {
  const recent = [...events].reverse();
  const terminal = recent.find(event => event.stage === 'completed');
  const closed = !!terminal || ['COMPLETED', 'CANCELLED_DURING_EXECUTION', 'CANCELLED_BEFORE_START'].includes(queueStatus ?? '');
  const kickoff = recent.find(event => event.stage === 'generation');
  const attempt = recent.find(event => event.stage === 'attempt_started');
  const generated = recent.find(event => ['artifact_saved', 'generation_stopped'].includes(event.stage));
  const phaseStart = recent.find(event => event.stage === 'phase_started');
  const current = events.at(-1);
  const paused = ['quota_wait', 'provider_paused', 'cancellation_requested'].includes(current?.stage ?? '') ||
    ['WAITING_FOR_QUOTA', 'WAITING_FOR_GATEWAY', 'PAUSED', 'CANCEL_REQUESTED'].includes(queueStatus ?? '');
  const generationActive = !!kickoff && !closed && !paused && !phaseStart
    && (!generated || events.indexOf(generated) < events.indexOf(attempt ?? kickoff));
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    if (closed || !kickoff) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [closed, kickoff]);
  const elapsed = (at?: string) => at ? Math.max(0, (now - Date.parse(at)) / 1000) : undefined;
  const budgets = ['buggy', 'fixed'].map(revision => {
    const last = recent.find(event => event.revision === revision &&
      ['phase_started', 'phase_result'].includes(event.stage));
    const initial = kickoff?.budget != null && generated?.stage === 'artifact_saved' && generated.generation_seconds != null
      ? Math.max(0, kickoff.budget - generated.generation_seconds) : undefined;
    const spent = last?.stage === 'phase_result' ? last.result?.duration :
      last?.stage === 'phase_started' && !closed ? elapsed(last.at) : undefined;
    return {revision, stage: last, value: last ? last.budget == null || spent == null ? undefined
      : Math.max(0, last.budget - spent) : initial};
  });
  const outcome = (closed ? summary?.metrics : undefined) ?? terminal?.metrics ?? recent.find(event => event.outcomes)?.outcomes;
  const generationElapsed = generationActive ? elapsed(attempt?.at ?? kickoff?.at) : undefined;
  const generationBudget = attempt?.generation_budget ?? kickoff?.budget;
  const openDelivery = budgets.some(({stage}) => stage?.stage === 'phase_started' && stage.delivery_id);
  const incomplete = (closed && summary?.incomplete) || terminal?.observation_delivery_incomplete ||
    (closed && openDelivery) || budgets.some(({stage}) => stage?.result?.observation_delivery_incomplete);
  const pending = !closed && openDelivery;
  const properties = new Map<string, PropertyStats>();
  for (const event of events) {
    if (event.property?.id) properties.set(`${revisionLabel(event.revision)} / ${phaseLabel(event.phase)} / ${event.property.id}`, event.property);
  }
  if (!events.length) return null;
  return <section aria-label="Диагностика прогона">
    <h2>Диагностика прогона</h2>
    {events[0].settings?.execution_order && <p>Протокол исполнения {events[0].settings.execution_order}</p>}
    <RunMode provider={events[0].provider} profile={events[0].settings?.generation_profile}
      historical={events.some(event => event.stage === 'technical_reexecution')} />
    <p >Генерация · {generated?.stage === 'artifact_saved' && !generationActive ? 'Артефакт сохранён' :
      generationActive ? 'Выполняется' : generated?.reason ?? (paused || closed ? current?.reason ?? 'Остановлено' : 'Ожидание')}
      {attempt?.attempt != null && ` · попытка ${attempt.attempt}`}
      {generated?.generation_seconds != null && ` · записанное G ${seconds(generated.generation_seconds)}`}
      {generationElapsed != null && ` · прошло ${seconds(generationElapsed)}`}
      {generationElapsed != null && generationBudget != null &&
        ` · оценка остатка ${seconds(Math.max(0, generationBudget - generationElapsed))}`}</p>
    <dl className="report-timing">{budgets.map(({revision, stage, value}) => <div key={revision}>
      <dt>{revisionLabel(revision)} · оценка остатка бюджета</dt><dd>{seconds(value)}</dd>
      {value == null && stage?.budget != null && <dd>Бюджет этапа {seconds(stage.budget)}</dd>}
      {stage && <dd>{phaseLabel(stage.phase)} · {stage.result?.status ? ru(stage.result.status) : (closed ? 'Результат этапа отсутствует' : 'Выполняется')}
        {stage.result?.stop_reason && ` · ${ru(stage.result.stop_reason)}`}
        {stage.result?.completed_checks != null && ` · ${stage.result.completed_checks} завершённых проверок`}
        {stage.result?.counters?.unique_inputs != null && ` · ${stage.result.counters.unique_inputs} уникальных входов`}
        {stage.result?.counters?.counterexamples != null && ` · ${stage.result.counters.counterexamples} контрпримеров`}
        {stage.result?.counters?.technical_errors != null && ` · ${stage.result.counters.technical_errors} технических ошибок`}</dd>}
    </div>)}</dl>
    <PropertyTable rows={[...properties]} />
    {pending && !incomplete && <p role="status">Первичные события ещё доставляются</p>}
    {incomplete && !outcome && <p role="status">Доставка первичных событий неполная</p>}
    <ExecutionEvidence summary={summary} runId={runId} />
    {!summary && <ReplayCoverage coverage={terminal?.replay_coverage} />}
    {outcome && <OutcomeEvidence metrics={outcome} incomplete={incomplete}
      blockers={[terminal?.reason, ...Object.values(terminal?.unknown_reasons ?? {}).flat(),
        ...budgets.map(({stage}) => stage?.result?.stop_reason)]
        .filter((reason): reason is string => !!reason && reason !== 'COMPLETED')} />}
  </section>;
}
