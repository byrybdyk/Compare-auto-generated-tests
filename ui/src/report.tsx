import {useEffect, useState} from 'react';
import {Paged} from './paged';
import {RunJournal} from './journal';
import {SessionPdf} from './session-pdf';
import {ExecutionEvidence, OutcomeEvidence, PropertyTable, ReplayCoverage, RunMode, phaseLabel, revisionLabel, seconds,
  type ExecutionDiagnostics, type PhaseResult} from './diagnostics';
import {ru} from './labels';

type Metric = {lower: number | null; upper: number | null; defined: number | null;
  defects: number; covered_defects: number; coverage: number | null; defined_runs: number;
  unknown_runs: number; denominator: number};
type Group = {provider: string; model: string | null; method: string; requirements: string;
  protocol_version?: string; generation_profile?: string;
  intermediate: boolean; scientific: boolean; D: Metric; F: Metric; F_all?: Metric;
  planned_runs: number; started_runs: number; quota_interruptions: number; quota_wait_seconds: number};
type Phase = {revision: string; phase: string; count: number; duration: number | null;
  result: PhaseResult & {observation_journal_seconds?: number; observation_transfer_seconds?: number}};
type GenerationAttempt = {attempt: number; elapsed_seconds: number; cumulative_seconds: number;
  job_id?: string; budget_seconds?: number; remaining_seconds?: number; reason?: string; recovery?: string;
  http?: {route: string; status: number}[]; evidence?: Record<string, unknown>};
export type Run = {id: string; number: number; provider: string; model?: string; method: string; requirements: string;
  defect: string;
  observation_delivery_incomplete?: boolean;
  protocol_version?: string; classification_version?: string; execution_counters?: Record<string, number>;
  settings?: {budget?: number; repeat_index?: number; generation_profile?: string; seeds?: Record<string, number>};
  status: string; reason: string | null; generation_seconds: number | null; phase_seconds: number | null;
  elapsed_seconds: number | null; metrics: {D: number | string; F: number | string; F_all?: number | string};
  unknown_reasons?: Record<string, string[]>; replay_coverage?: Record<string, number | null>;
  execution_diagnostics?: ExecutionDiagnostics;
  execution_budget?: {available_per_revision: number | null};
  attempts: number; phases: Phase[]; remaining: Record<string, number>;
  generation_attempts?: GenerationAttempt[];
  rechecks: Record<string, number>;
  failing_inputs: {revision: string; input: unknown; caseId?: string}[];
  evidence: {context?: {requirements?: string}; artifact_saved?: {code?: string};
    technical_reexecution?: {source_run_id?: string; historical_generation_seconds?: number; execution_budget_seconds?: number};
    completed?: {replay_counts?: {completed: number; recorded: number}; exploration?: PhaseResult}};
};
type Report = {intermediate: boolean; descriptive_groups: Group[]; runs: Run[]};

function ExperimentSummary({sessionId}: {sessionId: string}) {
  const [open, setOpen] = useState(false);
  const url = `/api/sessions/${encodeURIComponent(sessionId)}/experiment-summary`;
  return <section aria-label="Сводка эксперимента" className="report-run">
    <h2>Сводка эксперимента</h2>
    <div className="report-summary-actions">
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)}>
        {open ? 'Скрыть сводку эксперимента' : 'Просмотреть сводку эксперимента'}
      </button>
      <a href={url} target="_blank" rel="noopener">Открыть на отдельной странице</a>
      <a href={`${url}?download=true`}>Скачать автономный HTML</a>
    </div>
    <SessionPdf sessionId={sessionId} scientific />
    {open && <iframe className="report-summary-frame" src={url} title="Предпросмотр сводки эксперимента" sandbox="" />}
  </section>;
}
const rate = (value: number | null) => value == null ? 'Не применимо' : `${(100 * value).toFixed(1)}%`;
const savedRequirements = (run: Run) => run.evidence.context?.requirements;
const counterLabels: Record<string, string> = {
  generated_cases: 'Сгенерированные случаи', examples: 'Примеры Hypothesis', precondition_skips: 'Пропуски по предусловию',
  started_checks: 'Начатые проверки', completed_checks: 'Завершённые проверки', passes: 'PASS', failures: 'FAIL',
  unique_inputs: 'Уникальные входы по этапам', technical_errors: 'Технические ошибки', unfinished_checks: 'Незавершённые проверки', counterexamples: 'Контрпримеры',
};

function RunDetails({run, selected}: {run: Run; selected: boolean}) {
  const phases = run.phases;
  const code = run.evidence.artifact_saved?.code;
  const reexecution = run.evidence.technical_reexecution;
  const completed = run.evidence.completed;
  const replay = completed?.replay_counts;
  const blockers = [run.reason, completed?.exploration?.stop_reason, ...Object.values(run.unknown_reasons ?? {}).flat(),
    ...phases.map(phase => phase.result.stop_reason)]
    .filter((reason): reason is string => !!reason && reason !== 'COMPLETED');
  if (Object.keys(run.rechecks).some(key => key.endsWith('NOT_RECHECKED'))) blockers.push('Перепроверка не завершена');
  const recorded = run.generation_seconds == null && run.phase_seconds == null ? null
    : (run.generation_seconds ?? 0) + (run.phase_seconds ?? 0);
  return <details className="report-run" open={selected}>
    <summary>Прогон {run.number} · {run.method} / {ru(run.requirements)} · {ru(run.status)} · D {run.metrics.D} / F {run.metrics.F}</summary>
    <div className="report-run-body">
      <p><strong>ID прогона</strong> <code className="session-id">{run.id}</code></p>
      {run.protocol_version && <p>Протокол {run.protocol_version}
        {run.classification_version && <> / {run.classification_version}</>}
        {run.settings?.seeds && <> · повтор {run.settings.repeat_index} · seed LLM {run.settings.seeds.llm}</>}</p>}
      <RunMode provider={run.provider} profile={run.settings?.generation_profile} historical={!!reexecution} />
      {run.reason && <p><strong>Причина остановки прогона</strong> {ru(run.reason)}</p>}
      <OutcomeEvidence metrics={run.metrics} incomplete={run.observation_delivery_incomplete} blockers={blockers} />
      <ExecutionEvidence summary={run.execution_diagnostics} runId={run.id} />
      {!run.execution_diagnostics && <ReplayCoverage coverage={run.replay_coverage} />}
      <dl className="report-timing">
        <div><dt>{run.elapsed_seconds == null ? 'Учтённое время' : 'Прошедшее время'}</dt>
          <dd>{seconds(run.elapsed_seconds ?? recorded)}</dd></div>
        <div><dt>Генерация</dt><dd>{seconds(run.generation_seconds)}</dd></div>
        <div><dt>Исполнение</dt><dd>{seconds(run.phase_seconds)}</dd></div>
        <div><dt>Попытки</dt><dd>{run.attempts}</dd></div>
        {['buggy', 'fixed'].map(revision => <div key={revision}>
          <dt>{revisionLabel(revision)} · последняя оценка остатка бюджета</dt>
          <dd>{seconds(run.remaining[revision] ?? run.execution_budget?.available_per_revision)}</dd>
        </div>)}
      </dl>
      {!!run.generation_attempts?.length && <details>
        <summary>Попытки генерации и затраченное время</summary>
        <table>
          <thead><tr><th>Попытка</th><th>Задание шлюза</th><th>Время</th><th>Суммарное G</th>
            <th>Остаток</th><th>Итог</th></tr></thead>
          <tbody>{run.generation_attempts.map(attempt => <tr key={attempt.attempt}>
            <td>{attempt.attempt}</td><td><code>{attempt.job_id ?? '—'}</code></td>
            <td>{seconds(attempt.elapsed_seconds)}</td><td>{seconds(attempt.cumulative_seconds)}</td>
            <td>{seconds(attempt.remaining_seconds ?? (attempt.budget_seconds == null ? null
              : Math.max(0, attempt.budget_seconds - attempt.elapsed_seconds)))}</td>
            <td>{[attempt.reason, attempt.recovery].filter(Boolean).map(ru).join(' / ') || '—'}
              {(attempt.http?.length || attempt.evidence && Object.keys(attempt.evidence).length) ? <details>
                <summary>Данные шлюза</summary>
                <pre>{JSON.stringify({http: attempt.http, ...attempt.evidence}, null, 2)}</pre>
              </details> : null}
            </td>
          </tr>)}</tbody>
        </table>
      </details>}
      {run.elapsed_seconds == null && recorded != null && <small>Учтённое время включает сохранённые длительности этапов.</small>}
      {reexecution && <p>Техническое повторное исполнение <code>{reexecution.source_run_id}</code>
        {' · '}историческое G {seconds(reexecution.historical_generation_seconds)}
        {' · '}T−G на ревизию {seconds(reexecution.execution_budget_seconds)}</p>}
      {!run.execution_diagnostics && (Object.keys(run.rechecks).length > 0 || replay || completed?.exploration) &&
        <details><summary>Перепроверка, повторное исполнение и исследование</summary>
          <dl className="report-timing">
            {Object.entries(run.rechecks).map(([label, count]) => <div key={label}>
              <dt>Перепроверка · {label.split(' / ').map(ru).join(' / ')}</dt><dd>{count}</dd>
            </div>)}
            {replay && <div><dt>Повторное исполнение на Fixed · есть результат</dt><dd>{replay.completed} / {replay.recorded}</dd></div>}
            {completed?.exploration && <div><dt>Исследование</dt>
              <dd>{ru(completed.exploration.status)}{completed.exploration.stop_reason && ` · ${ru(completed.exploration.stop_reason)}`}</dd></div>}
          </dl>
        </details>}
      {!!Object.keys(run.execution_counters ?? {}).length && <>
        <h3>Счётчики исполнения</h3>
        <dl className="report-timing">{Object.entries(run.execution_counters ?? {})
          .filter(([key]) => !run.execution_diagnostics || !['unique_inputs', 'repeat_inputs', 'input_observations'].includes(key))
          .map(([key, value]) =>
          <div key={key}><dt>{counterLabels[key] ?? key}</dt><dd>{value}</dd></div>)}</dl>
      </>}
      <h3>Входы с ошибками</h3>
      {run.failing_inputs.length ? <>
        <ul className="report-inputs">{run.failing_inputs.map((input, index) =>
          <li key={index}><strong>{revisionLabel(input.revision)}{input.caseId && <> / {input.caseId}</>}</strong>
            <pre>{JSON.stringify(input.input, null, 2)}</pre></li>)}</ul>
        <p>Показана выборка входов. Полные записи доступны в категории «Находки и перепроверки».</p>
      </> : <p>В сводке нет входов с ошибками. Доступные записи находятся в журнале первичных событий.</p>}
      <div className="report-review-grid">
        <section>
          <h3>Требования · {ru(run.requirements)}</h3>
          {savedRequirements(run)
            ? <pre className="report-requirements">{savedRequirements(run)}</pre>
            : <p>Текст требований отсутствует в записи прогона.</p>}
        </section>
        <section>
          <h3>Код тестов</h3>
          {code ? <pre><code>{code}</code></pre> : <p>Исполняемый тест отсутствует в записи прогона.</p>}
        </section>
      </div>
      {!!phases.length && <><h3>Этапы исполнения</h3><ul className="report-phases">
        {phases.map((phase, index) => <li key={index}>
          <strong>{revisionLabel(phase.revision)} / {phaseLabel(phase.phase)}</strong>
          {' · '}{ru(phase.result.status)}{' · '}{phase.count} записей · {seconds(phase.duration)}
          {phase.result.stop_reason && <small> · {ru(phase.result.stop_reason)}</small>}
          {phase.result?.delivered_observations != null && <details>
            <summary>Первичные события {phase.result.observation_delivery_incomplete ? 'доставлены частично' : 'доставлены'}</summary>
            <dl className="report-timing">
              <div><dt>Журнал Runner</dt><dd>{phase.result.runner_observations ?? 'Неизвестно'}</dd></div>
              <div><dt>Сохранено в Worker</dt><dd>{phase.result.delivered_observations}</dd></div>
              {phase.result.runner_observations != null && <div><dt>Ожидает доставки</dt>
                <dd>{phase.result.runner_observations - phase.result.delivered_observations}</dd></div>}
              <div><dt>Запись журнала</dt><dd>{seconds(phase.result.observation_journal_seconds ?? null)}</dd></div>
              <div><dt>Время передачи</dt><dd>{seconds(phase.result.observation_transfer_seconds ?? null)}</dd></div>
            </dl>
          </details>}
          <PropertyTable rows={Object.entries(phase.result.properties ?? {})} />
        </li>)}
      </ul></>}
      <h3>Воспроизводимость</h3>
      <details><summary>Промпты и сохранённые данные</summary>
        {run.settings?.seeds && <pre>{JSON.stringify(run.settings.seeds, null, 2)}</pre>}
        <p>Промпты, входы и журналы доступны в первичных событиях.</p>
      </details>
      <RunJournal runId={run.id} />
    </div>
  </details>;
}

export function SessionReport({sessionId, selectedRunId}: {sessionId: string; selectedRunId?: string | null}) {
  const [report, setReport] = useState<Report>();
  const [error, setError] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    setReport(undefined);
    async function refresh() {
      try {
        const response = await fetch(`/api/sessions/${sessionId}/report?compact=true`, {signal: controller.signal});
        if (!response.ok) throw new Error();
        const data: Report = await response.json();
        if (controller.signal.aborted) return;
        setReport(data); setError(false);
        if (data.runs.some(run => !['COMPLETED', 'CANCELLED_DURING_EXECUTION', 'CANCELLED_BEFORE_START'].includes(run.status))) {
          timer = setTimeout(refresh, 3000);
        }
      } catch {
        if (!controller.signal.aborted) { setError(true); timer = setTimeout(refresh, 1000); }
      }
    }
    void refresh();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [sessionId]);
  if (!report) return <p role="status">{error ? 'Восстанавливаем соединение с отчётом…' : 'Загрузка отчёта сессии…'}</p>;
  const full = report.runs.find(run => run.requirements === 'Full' && savedRequirements(run));
  const short = report.runs.find(run => run.requirements === 'Short' && savedRequirements(run));
  const hasSummary = report.runs.length > 0 && new Set(report.runs.map(run => run.defect)).size === 1
    && report.runs.every(run => run.status === 'COMPLETED' && run.protocol_version === 'generation-4'
      && ['A', 'C'].includes(run.method) && ['Full', 'Short'].includes(run.requirements));
  return <section aria-label="Сравнение прогонов сессии">
    {hasSummary && <ExperimentSummary key={sessionId} sessionId={sessionId} />}
    <h2>{report.intermediate ? 'Промежуточные описательные результаты' : 'Описательные результаты'}</h2>
    <p>Все дефекты имеют равный вес. Для D и F показаны определённые исходы и охват.</p>
    {report.descriptive_groups.map((group, index) => <div key={index}>
      <h3>{group.provider} / {group.model ?? 'контрольный пример'} / {group.method} / {ru(group.requirements)}</h3>
      {group.provider === 'Mock' && <p>Mock · технические проверки вне научной выборки.</p>}
      {group.provider !== 'Mock' && !group.scientific && <p>Технический или пилотный прогон вне научной выборки.</p>}
      {group.intermediate && <p>Промежуточный итог. Начато {group.started_runs} из {group.planned_runs}.</p>}
      <table><thead><tr><th>Метрика</th><th>Нижняя граница</th><th>Верхняя граница</th><th>По определённым</th><th>Охват дефектов</th><th>Определено / неопределённые</th><th>Знаменатель</th></tr></thead>
        <tbody>{([['D', group.D], ['F', group.F], ['F_all', group.F_all]] as const).map(([name, value]) => value && <tr key={name}>
          <th>{name}</th><td>{rate(value.lower)}</td><td>{rate(value.upper)}</td><td>{rate(value.defined)}</td>
          <td>{value.covered_defects} / {value.defects} ({rate(value.coverage)})</td>
          <td>{value.defined_runs} / {value.unknown_runs}</td><td>{value.denominator || 'Не применимо'}</td>
        </tr>)}</tbody></table>
      <p>Прерывания по квоте {group.quota_interruptions}. Ожидание {group.quota_wait_seconds.toFixed(3)} s.</p>
    </div>)}
    <p>Отменённые сессии отображаются как промежуточные. Парный анализ, бутстрэп и проверка H1/H2 проводятся по корпусу.</p>
    <h3>Прогоны</h3>
    {full && short && <details className="report-requirements-comparison">
      <summary>Сравнить полные и краткие требования</summary>
      <div className="report-run-body report-review-grid">
        <section><h4>Полные требования</h4><pre className="report-requirements">{savedRequirements(full)}</pre></section>
        <section><h4>Краткие требования</h4><pre className="report-requirements">{savedRequirements(short)}</pre></section>
      </div>
    </details>}
    <Paged key={selectedRunId} count={report.runs.length} label="Страницы прогонов" size={20}
      initialIndex={Math.max(0, report.runs.findIndex(run => run.id === selectedRunId))}>{(start, end) =>
        report.runs.slice(start, end).map((run, index) =>
          <RunDetails key={run.id} run={run} selected={selectedRunId ? run.id === selectedRunId : start + index === 0} />)}
    </Paged>
  </section>;
}
