import {useEffect, useState} from 'react';
import {Paged} from './paged';

type Metric = {lower: number | null; upper: number | null; defined: number | null;
  defects: number; covered_defects: number; coverage: number | null; defined_runs: number;
  unknown_runs: number; denominator: number};
type Group = {provider: string; model: string | null; method: string; requirements: string;
  protocol_version?: string; generation_profile?: string;
  intermediate: boolean; scientific: boolean; D: Metric; F: Metric;
  planned_runs: number; started_runs: number; quota_interruptions: number; quota_wait_seconds: number};
type TestInput = {args: unknown[]; kwargs: Record<string, unknown>};
type Candidate = {id: string; input: TestInput};
type CaseResult = {id?: string; input?: TestInput; status: string; detail?: string};
type Result = {status?: string; duration?: number; logs?: string; candidates?: (unknown[] | Candidate)[];
  counters?: Record<string, number>; case_results?: CaseResult[];
  properties?: Record<string, {examples?: number; unique_inputs?: number; reason: string}>};
type Phase = {stage: string; revision?: string; phase?: string; arguments?: unknown[]; budget?: number;
  selection?: Candidate;
  result?: Result; buggy?: Result; fixed?: Result; exploration?: Result;
  replays?: {arguments: unknown[]; result: Result}[]};
type RunEvent = {stage: string; revision?: string; arguments?: unknown[]; check?: {arguments: unknown[]};
  requirements?: string; case_id?: string; input?: TestInput;
  event?: {type: string; prompt?: string; schema?: unknown; cache_reset?: {model_unloaded: boolean; seconds: number}}; code?: string};
type Run = {id: string; number: number; provider: string; method: string; requirements: string;
  observation_delivery_incomplete?: boolean;
  protocol_version?: string; classification_version?: string; execution_counters?: Record<string, number>;
  settings?: {repeat_index?: number; seeds?: Record<string, number>};
  status: string; reason: string | null; generation_seconds: number | null; phase_seconds: number | null;
  elapsed_seconds: number | null; metrics: {D: number | string; F: number | string};
  attempts: number; phases: Phase[]; reproduction: unknown[]; events: RunEvent[]};
type Report = {intermediate: boolean; descriptive_groups: Group[]; runs: Run[]};
const rate = (value: number | null) => value == null ? 'N/A' : `${(100 * value).toFixed(1)}%`;
const seconds = (value: number | null) => value == null ? 'N/A' : `${value.toFixed(3)} s`;
const savedRequirements = (run: Run) => run.events.find(event => event.stage === 'context')?.requirements;
const counterLabels: Record<string, string> = {
  generated_cases: 'Generated cases', examples: 'Hypothesis examples', precondition_skips: 'Skipped by preconditions',
  started_checks: 'Started checks', completed_checks: 'Completed checks', passes: 'PASS', failures: 'FAIL',
  technical_errors: 'Technical errors', unfinished_checks: 'Unfinished checks', counterexamples: 'Counterexamples',
};

function RunDetails({run, selected}: {run: Run; selected: boolean}) {
  const phases = run.phases.flatMap((phase): Phase[] => phase.stage === 'legacy_terminal_results'
    ? [
      {stage: 'phase_result', revision: 'buggy', phase: run.method === 'C' ? 'search' : 'evaluate', result: phase.buggy},
      ...((phase.replays ?? []).map(replay => ({stage: 'phase_result', revision: 'fixed', phase: 'replay', ...replay}))),
      ...(phase.fixed && !phase.replays?.length
        ? [{stage: 'phase_result', revision: 'fixed', phase: 'evaluate', result: phase.fixed}] : []),
      ...(phase.exploration ? [{stage: 'phase_result', revision: 'fixed', phase: 'explore', result: phase.exploration}] : []),
    ] : [phase]);
  const code = run.events.find(event => event.stage === 'artifact_saved' && event.code)?.code
    ?? run.events.find(event => event.code)?.code;
  const check = run.events.find(event => event.stage === 'check')?.check;
  const failingInputs = new Map<string, {revision: string; input: unknown[] | TestInput; caseId?: string}>();
  const addInput = (revision: string, input?: unknown[] | TestInput, caseId?: string) => {
    if (input) failingInputs.set(JSON.stringify([revision, caseId, input]), {revision, input, caseId});
  };
  for (const event of run.events) {
    if (event.stage === 'counterexample') addInput('Buggy', event.input ?? event.arguments, event.case_id);
    if (event.stage === 'exploration_finding') addInput('Fixed', event.input ?? event.arguments, event.case_id);
  }
  for (const phase of phases) {
    const revision = phase.revision === 'buggy' ? 'Buggy' : 'Fixed';
    for (const candidate of phase.result?.candidates ?? []) {
      if (Array.isArray(candidate)) addInput(revision, candidate);
      else addInput(revision, candidate.input, candidate.id);
    }
    for (const result of phase.result?.case_results ?? []) {
      if (result.status === 'FAIL') addInput(revision, result.input, result.id);
    }
    if (!phase.result?.case_results && phase.result?.status === 'FAIL' && !['search', 'explore'].includes(phase.phase ?? '')) {
      addInput(revision, phase.arguments ?? (run.method === 'A' ? check?.arguments : undefined));
    }
  }
  const recorded = run.generation_seconds == null && run.phase_seconds == null ? null
    : (run.generation_seconds ?? 0) + (run.phase_seconds ?? 0);
  return <details className="report-run" open={selected}>
    <summary>Run {run.number} · {run.method} / {run.requirements} · {run.status} · D {run.metrics.D} / F {run.metrics.F}</summary>
    <div className="report-run-body">
      <p><strong>Run ID</strong> <code className="session-id">{run.id}</code></p>
      {run.protocol_version && <p>Protocol {run.protocol_version}
        {run.classification_version && <> / {run.classification_version}</>}
        {run.settings?.seeds && <> · repeat {run.settings.repeat_index} · LLM seed {run.settings.seeds.llm}</>}</p>}
      {run.reason && <p><strong>Outcome</strong> {run.reason}</p>}
      <dl className="report-timing">
        <div><dt>{run.elapsed_seconds == null ? 'Recorded time' : 'Elapsed time'}</dt>
          <dd>{seconds(run.elapsed_seconds ?? recorded)}</dd></div>
        <div><dt>Generation</dt><dd>{seconds(run.generation_seconds)}</dd></div>
        <div><dt>Runner</dt><dd>{seconds(run.phase_seconds)}</dd></div>
        <div><dt>Attempts</dt><dd>{run.attempts}</dd></div>
      </dl>
      {run.elapsed_seconds == null && recorded != null && <small>Recorded time sums available phase durations.</small>}
      {run.observation_delivery_incomplete && <p role="status">Primary evidence delivery incomplete</p>}
      {!!Object.keys(run.execution_counters ?? {}).length && <>
        <h3>Execution counts</h3>
        <dl className="report-timing">{Object.entries(run.execution_counters ?? {}).map(([key, value]) =>
          <div key={key}><dt>{counterLabels[key] ?? key}</dt><dd>{value}</dd></div>)}</dl>
      </>}
      <h3>Failing inputs</h3>
      {failingInputs.size ? <Paged count={failingInputs.size} label="Failing input pages">{(start, end) =>
        <ul className="report-inputs">{Array.from(failingInputs).slice(start, end).map(([key, input]) =>
        <li key={key}><strong>{input.revision}{input.caseId && <> / {input.caseId}</>}</strong>
          <pre>{JSON.stringify(input.input, null, 2)}</pre></li>
      )}</ul>}</Paged> : <p>No failing input was recorded.</p>}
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
          <strong>{phase.revision === 'buggy' ? 'Buggy' : 'Fixed'} / {phase.phase ?? phase.stage}</strong>
          {' · '}{phase.result?.status ?? 'UNKNOWN'}{' · '}{seconds(phase.result?.duration ?? null)}
          {phase.budget != null && <small> / {seconds(phase.budget)} budget</small>}
          {!!Object.keys(phase.result?.properties ?? {}).length && <ul>
            {Object.entries(phase.result?.properties ?? {}).map(([id, property]) =>
              <li key={id}>{id} · {property.examples ?? 0} examples · {property.unique_inputs ?? 0} unique inputs
                {' · '}{property.reason}</li>)}
          </ul>}
          {(phase.selection || !!phase.arguments?.length || phase.result?.logs || !!phase.result?.case_results?.length) && <details>
            <summary>Inputs and logs</summary>
            {(phase.selection || !!phase.arguments?.length) && <pre>{JSON.stringify(phase.selection ?? phase.arguments, null, 2)}</pre>}
            {!!phase.result?.case_results?.length && <ul>{phase.result.case_results.map((result, index) =>
              <li key={index}><strong>{result.id ?? 'Runner'} · {result.status}</strong>
                {result.input && <pre>{JSON.stringify(result.input, null, 2)}</pre>}
                {result.detail && <p>{result.detail}</p>}</li>)}</ul>}
            {phase.result?.logs && <pre>{phase.result.logs}</pre>}
          </details>}
        </li>)}
      </ul></>}
      <h3>Reproducibility</h3>
      <details><summary>Prompts and recorded evidence</summary>
        <pre>{JSON.stringify({seeds: run.settings?.seeds, reproduction: run.reproduction,
          generation: run.events.filter(event => event.event?.prompt || event.event?.type === 'request' || event.stage === 'context')}, null, 2)}</pre>
      </details>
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
        const response = await fetch(`/api/sessions/${sessionId}/report`, {signal: controller.signal});
        if (!response.ok) throw new Error();
        const data: Report = await response.json();
        if (controller.signal.aborted) return;
        setReport(data); setError(false);
        if (data.runs.some(run => !['COMPLETED', 'CANCELLED_DURING_EXECUTION', 'CANCELLED_BEFORE_START'].includes(run.status))) {
          timer = setTimeout(refresh, 1000);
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
  return <section aria-label="Session comparison">
    <h2>{report.intermediate ? 'Intermediate descriptive results' : 'Descriptive results'}</h2>
    <p>Each defect has equal weight. D and F use their own defined outcomes and coverage. N/A means no applicable denominator.</p>
    {report.descriptive_groups.map((group, index) => <div key={index}>
      <h3>{group.provider} / {group.model ?? 'controlled fixture'} / {group.method} / {group.requirements}</h3>
      {group.provider === 'Mock' && <p>Mock — technical checks, excluded from scientific results.</p>}
      {group.provider !== 'Mock' && !group.scientific && <p>Technical or pilot run, excluded from scientific results.</p>}
      {group.intermediate && <p>Intermediate: started {group.started_runs} of {group.planned_runs}. Unstarted runs are excluded.</p>}
      <table><thead><tr><th>Metric</th><th>Lower</th><th>Upper</th><th>Defined</th><th>Defect coverage</th><th>Known / UNKNOWN runs</th><th>Denominator</th></tr></thead>
        <tbody>{(['D', 'F'] as const).map(name => <tr key={name}>
          <th>{name}</th><td>{rate(group[name].lower)}</td><td>{rate(group[name].upper)}</td><td>{rate(group[name].defined)}</td>
          <td>{group[name].covered_defects} / {group[name].defects} ({rate(group[name].coverage)})</td>
          <td>{group[name].defined_runs} / {group[name].unknown_runs}</td><td>{group[name].denominator || 'N/A'}</td>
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
    {report.runs.map((run, index) =>
      <RunDetails key={run.id} run={run} selected={selectedRunId ? run.id === selectedRunId : index === 0} />)}
  </section>;
}
