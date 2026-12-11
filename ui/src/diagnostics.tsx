import {useEffect, useState} from 'react';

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

export const seconds = (value?: number | null) => value == null ? 'Not recorded' : `${value.toFixed(3)} s`;
export const revisionLabel = (revision?: string) => revision === 'buggy' ? 'Buggy' : revision === 'fixed' ? 'Fixed' : 'Revision unavailable';
const phaseLabels: Record<string, string> = {search: 'Search', evaluate: 'Evaluate', recheck: 'Recheck',
  replay: 'Replay', explore: 'Exploration', explore_recheck: 'Exploration recheck'};
export const phaseLabel = (phase?: string) => phaseLabels[phase ?? ''] ?? phase ?? 'Execution';

export function RunMode({provider, profile, historical}: {provider?: string; profile?: string; historical?: boolean}) {
  if (provider === 'Mock') return <p>Mode · Mock (technical)</p>;
  if (historical || profile === 'technical') return <p>Technical run — excluded from scientific results.</p>;
  if (profile === 'pilot') return <p>Pilot run — excluded from scientific results.</p>;
  return <p>{profile === 'experiment' ? 'Experiment profile' : 'Historical run · profile unavailable'}</p>;
}

export function PropertyTable({rows}: {rows: [string, PropertyStats][]}) {
  if (!rows.length) return null;
  return <table aria-label="Hypothesis properties"><thead><tr>{['Property', 'Examples', 'Unique inputs', 'Started',
    'PASS', 'FAIL', 'Skipped', 'Counterexamples', 'Stop reason'].map(label => <th key={label}>{label}</th>)}</tr></thead>
    <tbody>{rows.map(([id, stats]) => <tr key={id}><th>{id}</th>
      {[stats.examples, stats.unique_inputs, stats.started, stats.PASS, stats.FAIL, stats.PRECONDITION_SKIPPED,
        stats.counterexamples, stats.reason].map((value, index) => <td key={index}>{value ?? '—'}</td>)}
    </tr>)}</tbody>
  </table>;
}

export function OutcomeEvidence({metrics, incomplete, blockers}: {metrics: Outcomes; incomplete?: boolean; blockers: string[]}) {
  return <div>
    <p>Recorded outcome · D {metrics.D} / F {metrics.F}{metrics.F_all != null && <> / F_all {metrics.F_all}</>}</p>
    {incomplete && <p role="status">Primary evidence delivery incomplete</p>}
    {(metrics.D === 'UNKNOWN' || metrics.F === 'UNKNOWN' || metrics.F_all === 'UNKNOWN') &&
      <p>UNKNOWN · {[...new Set(blockers)].filter(Boolean).join(' · ') || 'No decisive outcome recorded'}</p>}
  </div>;
}

export function ReplayCoverage({coverage}: {coverage?: Record<string, number | null>}) {
  if (!coverage) return null;
  return <dl className="report-timing">
    <div><dt>Replay completion</dt><dd>{coverage.completed ?? '—'} / {coverage.selected ?? '—'} planned
      {' · '}{coverage.completed ?? '—'} / {coverage.saved} saved</dd></div>
    <div><dt>Omitted findings</dt><dd>{coverage.omitted ?? '—'}</dd></div>
    <div><dt>Replay property coverage</dt><dd>{coverage.replay_properties} / {coverage.finding_properties}</dd></div>
    <div><dt>Exploration</dt><dd>{coverage.exploration_checks} checks / {coverage.exploration_properties} properties</dd></div>
  </dl>;
}

export function LiveDiagnostics({events, queueStatus}: {
  events: (DiagnosticEvent & {property?: PropertyStats})[];
  queueStatus?: string;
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
  const outcome = terminal?.metrics ?? recent.find(event => event.outcomes)?.outcomes;
  const generationElapsed = generationActive ? elapsed(attempt?.at ?? kickoff?.at) : undefined;
  const generationBudget = attempt?.generation_budget ?? kickoff?.budget;
  const openDelivery = budgets.some(({stage}) => stage?.stage === 'phase_started' && stage.delivery_id);
  const incomplete = terminal?.observation_delivery_incomplete ||
    (closed && openDelivery) || budgets.some(({stage}) => stage?.result?.observation_delivery_incomplete);
  const pending = !closed && openDelivery;
  const properties = new Map<string, PropertyStats>();
  for (const event of events) {
    if (event.property?.id) properties.set(`${revisionLabel(event.revision)} / ${phaseLabel(event.phase)} / ${event.property.id}`, event.property);
  }
  if (!events.length) return null;
  return <section aria-label="Run diagnostics">
    <h2>Run diagnostics</h2>
    {events[0].settings?.execution_order && <p>Execution protocol {events[0].settings.execution_order}</p>}
    <RunMode provider={events[0].provider} profile={events[0].settings?.generation_profile}
      historical={events.some(event => event.stage === 'technical_reexecution')} />
    <p>Generation · {generated?.stage === 'artifact_saved' && !generationActive ? 'Artifact saved' :
      generationActive ? 'In progress' : generated?.reason ?? (paused || closed ? current?.reason ?? 'Stopped' : 'Waiting')}
      {attempt?.attempt != null && ` · attempt ${attempt.attempt}`}
      {generated?.generation_seconds != null && ` · recorded G ${seconds(generated.generation_seconds)}`}
      {generationElapsed != null && ` · elapsed ${seconds(generationElapsed)}`}
      {generationElapsed != null && generationBudget != null &&
        ` · remaining estimate ${seconds(Math.max(0, generationBudget - generationElapsed))}`}</p>
    <dl className="report-timing">{budgets.map(({revision, stage, value}) => <div key={revision}>
      <dt>{revisionLabel(revision)} remaining budget (estimate)</dt><dd>{seconds(value)}</dd>
      {value == null && stage?.budget != null && <dd>Recorded phase budget {seconds(stage.budget)}</dd>}
      {stage && <dd>{phaseLabel(stage.phase)} · {stage.result?.status ?? (closed ? 'No phase result recorded' : 'In progress')}
        {stage.result?.stop_reason && ` · ${stage.result.stop_reason}`}
        {stage.result?.completed_checks != null && ` · ${stage.result.completed_checks} completed checks`}
        {stage.result?.counters?.unique_inputs != null && ` · ${stage.result.counters.unique_inputs} unique inputs`}
        {stage.result?.counters?.counterexamples != null && ` · ${stage.result.counters.counterexamples} counterexamples`}
        {stage.result?.counters?.technical_errors != null && ` · ${stage.result.counters.technical_errors} technical errors`}</dd>}
    </div>)}</dl>
    <PropertyTable rows={[...properties]} />
    {pending && !incomplete && <p role="status">Primary evidence delivery pending</p>}
    {incomplete && !outcome && <p role="status">Primary evidence delivery incomplete</p>}
    <ReplayCoverage coverage={terminal?.replay_coverage} />
    {outcome && <OutcomeEvidence metrics={outcome} incomplete={incomplete}
      blockers={[terminal?.reason, ...Object.values(terminal?.unknown_reasons ?? {}).flat(),
        ...budgets.map(({stage}) => stage?.result?.stop_reason)]
        .filter((reason): reason is string => !!reason && reason !== 'COMPLETED')} />}
  </section>;
}
