import {useEffect, useState} from 'react';

type Metric = {lower: number | null; upper: number | null; defined: number | null;
  defects: number; covered_defects: number; coverage: number | null; defined_runs: number;
  unknown_runs: number; denominator: number};
type Group = {provider: string; model: string | null; method: string; requirements: string;
  intermediate: boolean; scientific: boolean; D: Metric; F: Metric;
  planned_runs: number; started_runs: number; quota_interruptions: number; quota_wait_seconds: number};
type Run = {id: string; status: string; reason: string | null; generation_seconds: number | null; phase_seconds: number | null;
  metrics: {D: number | string; F: number | string}; attempts: number; phases: unknown[]; reproduction: unknown[];
  events: {stage: string; event?: {type: string; prompt?: string; schema?: unknown}; code?: string}[]};
type Report = {intermediate: boolean; descriptive_groups: Group[]; runs: Run[]};
const rate = (value: number | null) => value == null ? 'N/A' : `${(100 * value).toFixed(1)}%`;
const seconds = (value: number | null) => value == null ? 'N/A' : `${value.toFixed(3)} s`;

export function SessionReport({sessionId}: {sessionId: string}) {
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
  return <section aria-label="Session comparison">
    <h2>{report.intermediate ? 'Intermediate descriptive results' : 'Descriptive results'}</h2>
    <p>Each defect has equal weight. D and F use their own defined outcomes and coverage. N/A means no applicable denominator.</p>
    {report.descriptive_groups.map((group, index) => <div key={index}>
      <h3>{group.provider} / {group.model ?? 'controlled fixture'} / {group.method} / {group.requirements}</h3>
      {!group.scientific && <p>Mock — technical checks, excluded from scientific results.</p>}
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
    {report.runs.map(run => <details key={run.id}>
      <summary>Run {run.id} / {run.status} / D {run.metrics.D} / F {run.metrics.F}</summary>
      <p>{run.reason}; attempts {run.attempts}; generation across attempts {seconds(run.generation_seconds)}; recorded execution {seconds(run.phase_seconds)}.</p>
      <h3>Phases, inputs, budgets, logs and outcomes</h3><pre>{JSON.stringify(run.phases, null, 2)}</pre>
      <h3>Reproducibility</h3><pre>{JSON.stringify(run.reproduction, null, 2)}</pre>
      <h3>Prompts, schema and generated artifacts</h3><pre>{JSON.stringify(run.events.filter(event => event.code || event.event?.prompt || event.event?.type === 'request' || event.stage === 'context'), null, 2)}</pre>
    </details>)}
  </section>;
}
