import {useEffect, useState} from 'react';
import {Paged} from './paged';
import {RunJournal} from './journal';
import {OutcomeEvidence, PropertyTable, ReplayCoverage, RunMode, phaseLabel, revisionLabel, seconds, type PhaseResult} from './diagnostics';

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
type Run = {id: string; number: number; provider: string; method: string; requirements: string;
  defect: string;
  observation_delivery_incomplete?: boolean;
  protocol_version?: string; classification_version?: string; execution_counters?: Record<string, number>;
  settings?: {repeat_index?: number; generation_profile?: string; seeds?: Record<string, number>};
  status: string; reason: string | null; generation_seconds: number | null; phase_seconds: number | null;
  elapsed_seconds: number | null; metrics: {D: number | string; F: number | string; F_all?: number | string};
  unknown_reasons?: Record<string, string[]>; replay_coverage?: Record<string, number | null>;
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
  return <section aria-label="Experiment Summary" className="report-run">
    <h2>Experiment Summary</h2>
    <div className="report-summary-actions">
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)}>
        {open ? 'Hide Experiment Summary' : 'Preview Experiment Summary'}
      </button>
      <a href={url} target="_blank" rel="noopener">Open full page</a>
      <a href={`${url}?download=true`}>Download standalone HTML</a>
    </div>
    {open && <iframe className="report-summary-frame" src={url} title="Experiment Summary preview" sandbox="" />}
  </section>;
}
const rate = (value: number | null) => value == null ? 'N/A' : `${(100 * value).toFixed(1)}%`;
const savedRequirements = (run: Run) => run.evidence.context?.requirements;
const counterLabels: Record<string, string> = {
  generated_cases: 'Generated cases', examples: 'Hypothesis examples', precondition_skips: 'Skipped by preconditions',
  started_checks: 'Started checks', completed_checks: 'Completed checks', passes: 'PASS', failures: 'FAIL',
  unique_inputs: 'Unique inputs (sum across phases)', technical_errors: 'Technical errors', unfinished_checks: 'Unfinished checks', counterexamples: 'Counterexamples',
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
  if (Object.keys(run.rechecks).some(key => key.endsWith('NOT_RECHECKED'))) blockers.push('Recheck incomplete');
  const recorded = run.generation_seconds == null && run.phase_seconds == null ? null
    : (run.generation_seconds ?? 0) + (run.phase_seconds ?? 0);
  return <details className="report-run" open={selected}>
    <summary>Run {run.number} · {run.method} / {run.requirements} · {run.status} · D {run.metrics.D} / F {run.metrics.F}</summary>
    <div className="report-run-body">
      <p><strong>Run ID</strong> <code className="session-id">{run.id}</code></p>
      {run.protocol_version && <p>Protocol {run.protocol_version}
        {run.classification_version && <> / {run.classification_version}</>}
        {run.settings?.seeds && <> · repeat {run.settings.repeat_index} · LLM seed {run.settings.seeds.llm}</>}</p>}
      <RunMode provider={run.provider} profile={run.settings?.generation_profile} historical={!!reexecution} />
      {run.reason && <p><strong>Run stop reason</strong> {run.reason}</p>}
      <OutcomeEvidence metrics={run.metrics} incomplete={run.observation_delivery_incomplete} blockers={blockers} />
      <ReplayCoverage coverage={run.replay_coverage} />
      <dl className="report-timing">
        <div><dt>{run.elapsed_seconds == null ? 'Recorded time' : 'Elapsed time'}</dt>
          <dd>{seconds(run.elapsed_seconds ?? recorded)}</dd></div>
        <div><dt>Generation</dt><dd>{seconds(run.generation_seconds)}</dd></div>
        <div><dt>Runner</dt><dd>{seconds(run.phase_seconds)}</dd></div>
        <div><dt>Attempts</dt><dd>{run.attempts}</dd></div>
        {['buggy', 'fixed'].map(revision => <div key={revision}>
          <dt>{revisionLabel(revision)} remaining budget (last recorded estimate)</dt>
          <dd>{seconds(run.remaining[revision] ?? run.execution_budget?.available_per_revision)}</dd>
        </div>)}
      </dl>
      {!!run.generation_attempts?.length && <details>
        <summary>Generation attempts and costs</summary>
        <table>
          <thead><tr><th>Attempt</th><th>Gateway job</th><th>Cost</th><th>Cumulative G</th>
            <th>Remaining</th><th>Outcome</th></tr></thead>
          <tbody>{run.generation_attempts.map(attempt => <tr key={attempt.attempt}>
            <td>{attempt.attempt}</td><td><code>{attempt.job_id ?? '—'}</code></td>
            <td>{seconds(attempt.elapsed_seconds)}</td><td>{seconds(attempt.cumulative_seconds)}</td>
            <td>{seconds(attempt.remaining_seconds ?? (attempt.budget_seconds == null ? null
              : Math.max(0, attempt.budget_seconds - attempt.elapsed_seconds)))}</td>
            <td>{[attempt.reason, attempt.recovery].filter(Boolean).join(' / ') || '—'}
              {(attempt.http?.length || attempt.evidence && Object.keys(attempt.evidence).length) ? <details>
                <summary>Gateway evidence</summary>
                <pre>{JSON.stringify({http: attempt.http, ...attempt.evidence}, null, 2)}</pre>
              </details> : null}
            </td>
          </tr>)}</tbody>
        </table>
      </details>}
      {run.elapsed_seconds == null && recorded != null && <small>Recorded time sums available phase durations.</small>}
      {reexecution && <p>Technical re-execution of <code>{reexecution.source_run_id}</code>
        {' · '}historical G {seconds(reexecution.historical_generation_seconds)}
        {' · '}T−G per revision {seconds(reexecution.execution_budget_seconds)}</p>}
      {(Object.keys(run.rechecks).length > 0 || replay || completed?.exploration) &&
        <details><summary>Recheck, Replay and Exploration</summary>
          <dl className="report-timing">
            {Object.entries(run.rechecks).map(([label, count]) => <div key={label}>
              <dt>Recheck · {label}</dt><dd>{count}</dd>
            </div>)}
            {replay && <div><dt>Fixed Replay · PASS or FAIL</dt><dd>{replay.completed} / {replay.recorded}</dd></div>}
            {completed?.exploration && <div><dt>Exploration</dt>
              <dd>{completed.exploration.status}{completed.exploration.stop_reason && ` · ${completed.exploration.stop_reason}`}</dd></div>}
          </dl>
        </details>}
      {!!Object.keys(run.execution_counters ?? {}).length && <>
        <h3>Execution counts</h3>
        <dl className="report-timing">{Object.entries(run.execution_counters ?? {}).map(([key, value]) =>
          <div key={key}><dt>{counterLabels[key] ?? key}</dt><dd>{value}</dd></div>)}</dl>
      </>}
      <h3>Failing inputs</h3>
      {run.failing_inputs.length ? <>
        <ul className="report-inputs">{run.failing_inputs.map((input, index) =>
          <li key={index}><strong>{revisionLabel(input.revision)}{input.caseId && <> / {input.caseId}</>}</strong>
            <pre>{JSON.stringify(input.input, null, 2)}</pre></li>)}</ul>
        <p>Sample of recorded inputs. Open Primary events and select Findings and rechecks to inspect the journal.</p>
      </> : <p>No failing input is listed in this summary. Check Primary events for recorded evidence.</p>}
      <div className="report-review-grid">
        <section>
          <h3>Requirements used · {run.requirements}</h3>
          {savedRequirements(run)
            ? <pre className="report-requirements">{savedRequirements(run)}</pre>
            : <p>No requirements text was saved for this run.</p>}
        </section>
        <section>
          <h3>Test code</h3>
          {code ? <pre><code>{code}</code></pre> : <p>No executable test was saved.</p>}
        </section>
      </div>
      {!!phases.length && <><h3>Execution phases</h3><ul className="report-phases">
        {phases.map((phase, index) => <li key={index}>
          <strong>{revisionLabel(phase.revision)} / {phaseLabel(phase.phase)}</strong>
          {' · '}{phase.result.status ?? 'UNKNOWN'}{' · '}{phase.count} recorded · {seconds(phase.duration)}
          {phase.result.stop_reason && <small> · {phase.result.stop_reason}</small>}
          {phase.result?.delivered_observations != null && <details>
            <summary>Primary evidence {phase.result.observation_delivery_incomplete ? 'incomplete' : 'delivered'}</summary>
            <dl className="report-timing">
              <div><dt>Runner journal</dt><dd>{phase.result.runner_observations ?? 'Unknown'}</dd></div>
              <div><dt>Committed by Worker</dt><dd>{phase.result.delivered_observations}</dd></div>
              {phase.result.runner_observations != null && <div><dt>Awaiting delivery</dt>
                <dd>{phase.result.runner_observations - phase.result.delivered_observations}</dd></div>}
              <div><dt>Journal writes</dt><dd>{seconds(phase.result.observation_journal_seconds ?? null)}</dd></div>
              <div><dt>Transfer elapsed</dt><dd>{seconds(phase.result.observation_transfer_seconds ?? null)}</dd></div>
            </dl>
          </details>}
          <PropertyTable rows={Object.entries(phase.result.properties ?? {})} />
        </li>)}
      </ul></>}
      <h3>Reproducibility</h3>
      <details><summary>Prompts and recorded evidence</summary>
        {run.settings?.seeds && <pre>{JSON.stringify(run.settings.seeds, null, 2)}</pre>}
        <p>Prompts, inputs and logs are available in Primary events.</p>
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
  if (!report) return <p role="status">{error ? 'Reconnecting report…' : 'Loading session report…'}</p>;
  const full = report.runs.find(run => run.requirements === 'Full' && savedRequirements(run));
  const short = report.runs.find(run => run.requirements === 'Short' && savedRequirements(run));
  const hasSummary = report.runs.length > 0 && new Set(report.runs.map(run => run.defect)).size === 1
    && report.runs.every(run => run.status === 'COMPLETED' && run.protocol_version === 'generation-4'
      && ['A', 'C'].includes(run.method) && ['Full', 'Short'].includes(run.requirements));
  return <section aria-label="Session comparison">
    {hasSummary && <ExperimentSummary key={sessionId} sessionId={sessionId} />}
    <h2>{report.intermediate ? 'Intermediate descriptive results' : 'Descriptive results'}</h2>
    <p>Each defect has equal weight. D and F use their own defined outcomes and coverage. N/A means no applicable denominator.</p>
    {report.descriptive_groups.map((group, index) => <div key={index}>
      <h3>{group.provider} / {group.model ?? 'controlled fixture'} / {group.method} / {group.requirements}</h3>
      {group.provider === 'Mock' && <p>Mock — technical checks, excluded from scientific results.</p>}
      {group.provider !== 'Mock' && !group.scientific && <p>Technical or pilot run, excluded from scientific results.</p>}
      {group.intermediate && <p>Intermediate: started {group.started_runs} of {group.planned_runs}. Unstarted runs are excluded.</p>}
      <table><thead><tr><th>Metric</th><th>Lower</th><th>Upper</th><th>Defined</th><th>Defect coverage</th><th>Known / UNKNOWN runs</th><th>Denominator</th></tr></thead>
        <tbody>{([['D', group.D], ['F', group.F], ['F_all', group.F_all]] as const).map(([name, value]) => value && <tr key={name}>
          <th>{name}</th><td>{rate(value.lower)}</td><td>{rate(value.upper)}</td><td>{rate(value.defined)}</td>
          <td>{value.covered_defects} / {value.defects} ({rate(value.coverage)})</td>
          <td>{value.defined_runs} / {value.unknown_runs}</td><td>{value.denominator || 'N/A'}</td>
        </tr>)}</tbody></table>
      <p>Quota interruptions {group.quota_interruptions}; wait {group.quota_wait_seconds.toFixed(3)} s.</p>
    </div>)}
    <p>Cancelled sessions are intermediate and excluded from completed scientific comparisons. Paired inference, bootstrap and hypothesis tests are deferred.</p>
    <h3>Runs</h3>
    {full && short && <details className="report-requirements-comparison">
      <summary>Compare Full and Short requirements</summary>
      <div className="report-run-body report-review-grid">
        <section><h4>Full requirements</h4><pre className="report-requirements">{savedRequirements(full)}</pre></section>
        <section><h4>Short requirements</h4><pre className="report-requirements">{savedRequirements(short)}</pre></section>
      </div>
    </details>}
    <Paged key={selectedRunId} count={report.runs.length} label="Run pages" size={20}
      initialIndex={Math.max(0, report.runs.findIndex(run => run.id === selectedRunId))}>{(start, end) =>
        report.runs.slice(start, end).map((run, index) =>
          <RunDetails key={run.id} run={run} selected={selectedRunId ? run.id === selectedRunId : start + index === 0} />)}
    </Paged>
  </section>;
}
