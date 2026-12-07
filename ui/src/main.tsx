import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { ExperimentHistory, PilotPreview, fetchHistory, type Settings } from "./experiments";
import "./style.css";
import {SessionReport} from './report';
import {Paged} from './paged';

type Event = {
  stage: string;
  provider?: string;
  settings?: {provenance?: {model: string; digest: string; prompt_version: string}};
  event?: {type: string; text?: string};
  budget?: number;
  code?: string;
  reason?: string;
  attempt?: number;
  generation_budget?: number;
  generation_seconds?: number;
  waiting_since?: number;
  next_probe_at?: number;
  wait_seconds?: number;
  buggy?: {status: string; logs: string};
  fixed?: {status: string; logs: string};
  arguments?: unknown[];
  replays?: {arguments: unknown[]; result: {status: string; logs?: string}; reproduction?: string; fixed_reproduction?: string}[];
  replay_completed?: boolean;
  exploration?: {status: string; logs?: string; completed_checks?: number};
  exploration_completed?: boolean;
  reproduction?: string;
  fixed_reproduction?: string;
  metrics?: {D: number | string; F: number | string};
  revision?: string;
  phase?: string;
  property?: {id: string; examples?: number; unique_inputs?: number; reason?: string};
};

type RunSummary = {
  id: string;
  number: number;
  settings: {requirements: string[]; methods?: string[]};
  status: "QUEUED" | "RUNNING" | "COMPLETED" | "WAITING_FOR_QUOTA" | "PAUSED" | "CANCEL_REQUESTED" | "CANCELLED_DURING_EXECUTION" | "CANCELLED_BEFORE_START";
};

type SessionSummary = {planned: number; started: number; completed: number; terminal: number;
  cancelled_before_start: number; cancelled_during_execution: number; intermediate_denominator: number | null;
  cancel_requested_at: string | null; cancel_finished_at: string | null; cancel_reason: string | null;
  cancellation_seconds?: number | null};

const views = {experiments: "Experiments", new: "New Experiment", monitor: "Live Monitor", reports: "Reports"} as const;
type View = keyof typeof views;

function currentView(): View {
  const params = new URLSearchParams(location.search);
  const key = params.get("view");
  return key && Object.hasOwn(views, key) ? key as View : params.has("run") ? "monitor" : "new";
}

function RawEvents({runId}: {runId: string}) {
  const [before, setBefore] = useState<number | null>(null);
  const [page, setPage] = useState<{entries: {id: number; event: Event}[]; before: number | null}>();
  const [error, setError] = useState("");
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    setPage(undefined);
    setError("");
    const query = before === null ? "" : `?before=${before}`;
    fetch(`/api/runs/${runId}/events${query}`, {signal: controller.signal}).then(response => {
      if (!response.ok) throw new Error("Could not read primary events.");
      return response.json();
    }).then(data => {
      if (!controller.signal.aborted) setPage(data);
    }).catch(() => {
      if (!controller.signal.aborted) setError("Could not read primary events.");
    });
    return () => controller.abort();
  }, [runId, before, open]);
  return <details onToggle={event => setOpen(event.currentTarget.open)}>
    <summary>Primary events</summary>
    {open && <>
      {error && <p role="alert">{error}</p>}
      {page && <>
        <button type="button" disabled={before === null} onClick={() => setBefore(null)}>Newest</button>
        <button type="button" disabled={page.before === null} onClick={() => setBefore(page.before)}>Older</button>
        <pre>{JSON.stringify(page.entries, null, 2)}</pre>
      </>}
    </>}
  </details>;
}

function App() {
  const [provider, setProvider] = useState<"Mock" | "Ollama" | "Codex">("Mock");
  const [codexLogin, setCodexLogin] = useState<{url: string; user_code: string}>();
  const [startingCodexLogin, setStartingCodexLogin] = useState(false);
  const [providerStatuses, setProviderStatuses] = useState<
    Partial<Record<"Ollama" | "Codex", {message: string; ready: boolean}>>
  >({});
  const providerStatus = provider === "Mock" ? undefined : providerStatuses[provider];
  const [scenario, setScenario] = useState("success");
  const [view, setView] = useState<View>(currentView);
  const [theme, setTheme] = useState(() => localStorage.getItem("benchmark-theme") === "dark" ? "dark" : "light");
  const [copied, setCopied] = useState<Settings>();
  const copyDefect = copied?.defect;
  const [sessionId, setSessionId] = useState(() => new URLSearchParams(location.search).get("session"));
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [sessionSummary, setSessionSummary] = useState<SessionSummary>();
  const [budget, setBudget] = useState(120);
  const [repeats, setRepeats] = useState(1);
  const [masterSeed, setMasterSeed] = useState(42);
  const [queueOrder, setQueueOrder] = useState<'sequential' | 'randomized'>('sequential');
  const [profile, setProfile] = useState<'technical' | 'pilot' | 'experiment'>('experiment');
  const [method, setMethod] = useState("A");
  const methods = method === "Both" ? copied?.methods.length === 2 ? copied.methods : ["A", "C"] : [method];
  const [requirements, setRequirements] = useState("Full");
  const variants = requirements === "Both" ? copied?.requirements.length === 2 ? copied.requirements : ["Full", "Short"] : [requirements];
  const runCount = repeats * variants.length * methods.length;
  const valid = Number.isInteger(repeats) && repeats >= 1 && Number.isFinite(budget) && budget > 0
    && (provider === 'Mock' || (Number.isInteger(masterSeed) && masterSeed >= 0 && masterSeed <= 2147483647));
  const [id, setId] = useState(() => new URLSearchParams(location.search).get("run"));
  const [events, setEvents] = useState<Event[]>([]);
  const [reconnecting, setReconnecting] = useState(false);
  const [error, setError] = useState("");
  const [starting, setStarting] = useState(false);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("benchmark-theme", theme);
  }, [theme]);

  useEffect(() => {
    const copy = new URLSearchParams(location.search).get("copy");
    if (!copy) return;
    const controller = new AbortController();
    fetchHistory(controller.signal).then(history => {
      if (controller.signal.aborted) return;
      const settings = history.find(item => item.id === copy)?.settings;
      if (!settings) throw new Error("Could not find those experiment settings.");
      setBudget(settings.budget ?? 120);
      setMasterSeed(settings.master_seed ?? 42);
      setQueueOrder(settings.queue_order ?? 'sequential');
      setProfile(settings.generation_profile ?? 'experiment');
      if (settings.provider === "Codex") throw new Error("Archived Codex settings cannot be copied.");
      setProvider(settings.provider ?? "Mock");
      setScenario(settings.scenario ?? "success");
      setRepeats(settings.repeats);
      setMethod(settings.methods.length > 1 ? "Both" : settings.methods[0]);
      setRequirements(settings.requirements.length > 1 ? "Both" : settings.requirements[0]);
      setCopied({...settings, defect: settings.defect ?? "score-fixture"});
    }).catch(failure => {
      if (!controller.signal.aborted) setError(String(failure));
    });
    return () => controller.abort();
  }, []);
  useEffect(() => {
    if (!id) return;
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    let updateTimer: ReturnType<typeof setTimeout> | undefined;
    let source: EventSource | undefined;
    const controller = new AbortController();
    let first: {id: number; event: Event} | undefined;
    const timeline = new Map<number, Event>();
    const properties = new Map<string, {id: number; event: Event}>();
    let cursor = 0;
    let loaded = false;
    setEvents([]);
    function ingest(entry: {id: number; event: Event}) {
      const {id, event} = entry;
      first ??= entry;
      if (event.property) {
        properties.set(JSON.stringify([event.revision, event.phase, event.property.id]), entry);
      }
      if (event.stage !== 'property_progress') {
        timeline.set(id, event);
        const oldest = timeline.keys().next().value;
        if (timeline.size > 50 && oldest !== undefined) timeline.delete(oldest);
      }
    }
    const update = () => {
      if (updateTimer !== undefined) clearTimeout(updateTimer);
      updateTimer = undefined;
      const entries = new Map(timeline);
      if (first) entries.set(first.id, first.event);
      for (const {id, event} of properties.values()) entries.set(id, event);
      setEvents([...entries].sort(([left], [right]) => left - right).map(([, event]) => event));
    };
    async function reconnect() {
      try {
        source?.close();
        if (!loaded) {
          const response = await fetch(`/api/runs/${id}/monitor`, {signal: controller.signal});
          if (!response.ok) throw new Error("Could not read run.");
          const data: {entries: {id: number; event: Event}[]; cursor: number; terminal: boolean} = await response.json();
          if (!active) return;
          for (const entry of data.entries) ingest(entry);
          cursor = data.cursor;
          loaded = true;
          setReconnecting(false);
          update();
          if (data.terminal) return;
        }
        source = new EventSource(`/api/runs/${id}/stream?monitor_only=true&after=${cursor}`);
        source.onopen = () => { if (active) setReconnecting(false); };
        source.onmessage = message => {
          if (!active) return;
          try {
            const entry: {id: number; event: Event} = JSON.parse(message.data);
            if (entry.id <= cursor) return;
            ingest(entry);
            cursor = entry.id;
            if (entry.event.stage === 'completed') {
              update();
              source?.close();
            } else if (updateTimer === undefined) {
              updateTimer = setTimeout(update, 100);
            }
          } catch {
            source?.close();
            timer = setTimeout(reconnect, 500);
          }
        };
        source.onerror = () => {
          source?.close();
          if (active) { setReconnecting(true); timer = setTimeout(reconnect, 500); }
        };
      } catch {
        if (active) {
          setReconnecting(true);
          timer = setTimeout(reconnect, 500);
        }
      }
    }
    void reconnect();
    return () => {
      active = false;
      controller.abort();
      source?.close();
      clearTimeout(timer);
      if (updateTimer !== undefined) clearTimeout(updateTimer);
    };
  }, [id]);

  useEffect(() => {
    if (!sessionId) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function pollSession() {
      try {
        const response = await fetch(`/api/sessions/${sessionId}`, {signal: controller.signal});
        if (!response.ok) throw new Error("Could not read session.");
        const data: {runs: RunSummary[]; summary?: SessionSummary} = await response.json();
        if (controller.signal.aborted) return;
        setRuns(data.runs);
        setSessionSummary(data.summary);
        if (data.runs.some(run => !["COMPLETED", "CANCELLED_DURING_EXECUTION", "CANCELLED_BEFORE_START"].includes(run.status))) timer = setTimeout(pollSession, 300);
      } catch (failure) {
        if (!controller.signal.aborted) setError(String(failure));
      }
    }
    void pollSession();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [sessionId]);

  function selectRun(runId: string, session: string | null, target = view) {
    const params = new URLSearchParams({run: runId, view: target});
    if (session) params.set("session", session);
    history.replaceState(null, "", `?${params}`);
    setView(target);
    if (id !== runId) {
      setEvents([]);
      setId(runId);
    }
  }

  async function start(defect: string) {
    setStarting(true);
    setError("");
    try {
      const response = await fetch("/api/runs", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify(defect === "score-fixture"
          ? {defect, budget: copied?.budget, scenario}
          : {defect, budget, repeats, requirements: variants, methods, provider,
             ...(provider !== 'Mock' ? {master_seed: masterSeed, queue_order: queueOrder, generation_profile: profile} : {}),
             scenario: provider === "Mock" ? scenario : undefined}),
      });
      if (!response.ok) {
        const detail = response.status === 503 ? (await response.json()).detail : undefined;
        if (provider !== "Mock" && typeof detail === "string" && /^[A-Z_]+$/.test(detail)) {
          recordProviderStatus(provider, false, detail);
          return;
        }
        throw new Error(typeof detail === "string" ? detail : "Could not start run.");
      }
      const data: {id: string; session_id: string} = await response.json();
      setRuns([]);
      setSessionSummary(undefined);
      setSessionId(data.session_id);
      selectRun(data.id, data.session_id, "monitor");
    } catch (failure) {
      setError(String(failure));
    } finally {
      setStarting(false);
    }
  }

  function recordProviderStatus(target: "Ollama" | "Codex", ready: boolean, reason?: string, model?: string) {
    const codexReasons: Record<string, string> = {
      AUTH_REQUIRED: "Sign in to ChatGPT in the WSL Generation Service.",
      MODEL_MISMATCH: "GPT-6.2 Sol is unavailable for this ChatGPT account.",
      READINESS_BUSY: "Codex readiness check is busy. Check the connection again.",
    };
    let message: string;
    if (ready) {
      message = model ? `Ready: ${model}` : "Ready";
    } else if (target === "Ollama") {
      message = reason ? `Ollama unavailable: ${reason}` : "Ollama unavailable";
    } else {
      const code = reason ?? "SERVICE_UNAVAILABLE";
      message = codexReasons[code] ?? (code === "SERVICE_UNAVAILABLE"
        ? "WSL Generation Service unavailable." : `Codex unavailable: ${code}`);
    }
    setProviderStatuses(previous => ({...previous, [target]: {message, ready}}));
  }

  return <div className="layout">
    <aside aria-label="Sidebar">
      <p className="brand">Test Generation Benchmark</p>
      <nav aria-label="Experiment navigation">
        {(Object.entries(views) as [View, string][]).map(([key, title]) =>
          <a key={key} href={`?view=${key}`} aria-current={key === view ? "page" : undefined}>{title}</a>
        )}
      </nav>
      <button onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>
        {theme === "dark" ? "Light theme" : "Dark theme"}
      </button>
    </aside>
    <main>
    <h1>{views[view]}</h1>
    {view === "new" && <>
    <fieldset>
      <legend>BugsInPy pilot settings</legend>
      <label htmlFor="provider">Provider</label>
      <select id="provider" value={provider}
        onChange={event => {
          setProvider(event.target.value === "Codex" ? "Codex" : event.target.value === "Ollama" ? "Ollama" : "Mock");
          setCodexLogin(undefined);
        }}>
        <option>Mock</option><option value="Ollama">Ollama</option><option>Codex</option>
      </select>
      {provider === "Mock" && <><p role="status">Ready</p><label htmlFor="mock-scenario">Mock scenario</label><select id="mock-scenario" value={scenario} onChange={event => setScenario(event.target.value)}>
        <option value="success">Success</option><option value="quota_recover">Quota recovers</option>
        <option value="network_error">Network error</option><option value="authorization_error">Authorization required</option>
        <option value="unknown_error">Unknown provider error</option><option value="incomplete">Incomplete response</option>
        <option value="local_unavailable">Local service unavailable</option><option value="timeout">Timeout</option>
        <option value="invalid">Invalid generation</option><option value="fixed_false_positive">Fixed false positive</option>
      </select></>}
      {provider !== "Mock" && <>
        <label>Master seed <input type="number" min="0" max="2147483647" step="1" value={masterSeed}
          onChange={event => setMasterSeed(event.target.valueAsNumber)} /></label>
        <label>Queue order <select value={queueOrder}
          onChange={event => setQueueOrder(event.target.value === 'randomized' ? 'randomized' : 'sequential')}>
          <option value="sequential">Sequential</option><option value="randomized">Randomized</option>
        </select></label>
        <label>Generation profile <select value={profile}
          onChange={event => setProfile(event.target.value === 'technical' || event.target.value === 'pilot'
            ? event.target.value : 'experiment')}>
          <option value="experiment">Experiment</option><option value="pilot">Pilot</option>
          <option value="technical">Deterministic technical check</option>
        </select></label>
      </>}
      {provider === "Ollama" && <>
        <p>qwen2.5-coder:3b / Q4_K_M / context 4096</p>
        <button type="button" onClick={async () => {
          try {
            const response = await fetch("/api/providers/ollama");
            if (!response.ok) throw new Error();
            const status = await response.json();
            recordProviderStatus("Ollama", status.ready, status.reason, `${status.model} / ${status.digest}`);
          } catch { recordProviderStatus("Ollama", false); }
        }}>Check Ollama connection</button>
        <p role="status">{providerStatus?.message ?? "Readiness not checked"}</p>
      </>}
      {provider === "Codex" && <>
        <p>GPT-6.2 Sol</p>
        <button type="button" onClick={async () => {
          try {
            const response = await fetch("/api/providers/codex");
            if (!response.ok) throw new Error();
            const status = await response.json();
            if (status.ready) setCodexLogin(undefined);
            recordProviderStatus("Codex", status.ready, status.reason);
          } catch {
            recordProviderStatus("Codex", false);
          }
        }}>Check Codex connection</button>
        <p role="status">{providerStatus?.message ?? "Readiness not checked"}</p>
        {!codexLogin && <button type="button" disabled={startingCodexLogin} onClick={async () => {
          setStartingCodexLogin(true);
          try {
            const response = await fetch("/api/providers/codex/login", {
              method: "POST", headers: {"X-Benchmark-Intent": "chatgpt-device-login"},
            });
            if (!response.ok) throw new Error();
            setCodexLogin(await response.json());
          } catch {
            setError("Could not start the official ChatGPT sign-in.");
          } finally {
            setStartingCodexLogin(false);
          }
        }}>Sign in to ChatGPT</button>}
        {codexLogin && <p>
          <a href={codexLogin.url} target="_blank" rel="noreferrer">Open ChatGPT device sign-in</a>{" "}
          and enter <code>{codexLogin.user_code}</code>. Then check the connection again.
          {" "}<button type="button" onClick={() => setCodexLogin(undefined)}>Clear expired code</button>
        </p>}
      </>}
      <label htmlFor="method">Method</label> <select id="method" value={method} onChange={event => setMethod(event.target.value)}>
        <option>A</option><option>C</option><option value="Both">A and C</option>
      </select>
      <label>Run budget T (seconds) <input type="number" min="0.1" step="any" value={budget} onChange={event => setBudget(Number(event.target.value))} /></label>
      <label>Independent runs <input type="number" min="1" value={repeats} onChange={event => setRepeats(Number(event.target.value))} /></label>
      <label htmlFor="requirements-variant">Requirements</label> <select id="requirements-variant" value={requirements} onChange={event => setRequirements(event.target.value)}>
        <option>Full</option><option>Short</option><option>Both</option>
      </select>
      {valid && <p>Planned runs: {runCount}. Measured time at most {runCount * 2 * budget} seconds (N x 2T) for planned uninterrupted runs.
        This excludes environment setup, quota waits, interrupted generation attempts and other untimed operations.</p>}
    </fieldset>
    <PilotPreview />
    <div className="actions">
    {provider === "Mock" && (copyDefect === undefined || copyDefect === "score-fixture") ?
      <button disabled={starting} onClick={() => void start("score-fixture")}>Run experiment</button> : null}
    {copyDefect !== "score-fixture" &&
      <button disabled={starting || !valid || providerStatus?.ready === false}
        onClick={() => void start("youtube-dl-1")}>Run BugsInPy pilot</button>}
    </div>
    </>}
    {(view === "experiments" || ((view === "reports" || view === "monitor") && !id)) &&
      <ExperimentHistory view={view} />}
    {(view === "reports" || view === "monitor") && id && <>
    {sessionId && <p><strong>Experiment ID</strong> <code className="session-id">{sessionId}</code></p>}
    {runs.length > 0 && <section aria-label="Run queue">
      {sessionSummary && <>
        <p>Started {sessionSummary.started} / {sessionSummary.planned}; completed {sessionSummary.completed};
          cancelled during execution {sessionSummary.cancelled_during_execution}; before start {sessionSummary.cancelled_before_start}.
          Intermediate denominator {sessionSummary.intermediate_denominator ?? "N/A"}.</p>
        {sessionSummary.cancel_requested_at && <p>
          {sessionSummary.cancel_finished_at ? "Cancelled" : "Cancellation requested"}: {sessionSummary.cancel_reason} at {sessionSummary.cancel_requested_at}
          {sessionSummary.cancellation_seconds != null && `; cleanup ${sessionSummary.cancellation_seconds.toFixed(3)} s`}
        </p>}
        {sessionSummary.terminal < sessionSummary.planned && <button type="button" onClick={async () => {
          const response = await fetch(`/api/sessions/${sessionId}/cancel`, {
            method: "POST", headers: {"X-Benchmark-Intent": "cancel-session"},
          });
          if (!response.ok) setError("Could not cancel session.");
        }}>{sessionSummary.cancel_requested_at ? "Retry cancellation cleanup" : "Cancel session"}</button>}
        <a href={`/api/sessions/${sessionId}/export`}>Download session ZIP</a>
      </>}
      <p>{runs.find(run => run.status === "RUNNING")?.number
        ? `Running ${runs.find(run => run.status === "RUNNING")?.number} of ${runs.length}`
        : `${runs.filter(run => run.status === "COMPLETED").length} of ${runs.length} completed`}</p>
      <ol>{runs.map(run => <li key={run.id}>
        <button aria-current={run.id === id} onClick={() => selectRun(run.id, sessionId)}>
          Run {run.number} / {run.settings.methods?.[0] ?? "A"} / {run.settings.requirements[0]} / {run.status}
        </button>
      </li>)}</ol>
      {sessionId && (view === 'reports'
        ? <SessionReport sessionId={sessionId} selectedRunId={id} />
        : <a href={`/?view=reports&session=${sessionId}&run=${id}`}>Open session report</a>)}
    </section>}

    <RawEvents key={id} runId={id} />
    <section aria-live="polite">
      {events.at(-1)?.stage === "provider_paused" && <button type="button" onClick={async () => {
        const response = await fetch(`/api/runs/${id}/resume-generation`, {
          method: "POST", headers: {"X-Benchmark-Intent": "resume-generation"},
        });
        if (!response.ok) setError("Could not resume provider with the remaining budget.");
      }}>Retry with remaining budget</button>}
      {events[0]?.settings?.provenance?.model && <p>
        Model {events[0].settings.provenance.model} / digest {events[0].settings.provenance.digest}
        {" / "}{events[0].settings.provenance.prompt_version}
      </p>}
      {(() => {
        const progress = new Map<string, NonNullable<Event["property"]>>();
        for (const event of events) {
          if (event.property) progress.set(`${event.revision} / ${event.phase} / ${event.property.id}`, event.property);
        }
        return progress.size > 0 && <ul aria-label="Property progress">
          {[...progress].map(([label, property]) => <li key={label}>
            {label} · {property.examples ?? 0} examples · {property.unique_inputs ?? 0} unique inputs
            {property.reason && <> · {property.reason}</>}
          </li>)}
        </ul>;
      })()}
      {(() => {
        const timeline = events.flatMap((event, index) =>
          ["property_progress", "check_result"].includes(event.stage) ? [] : [{event, index}]);
        return <Paged key={id} count={timeline.length} label="Event pages" follow>{(start, end) =>
          timeline.slice(start, end).map(({event, index}) => <article key={index}>
        <h2>{event.stage}</h2>
        {event.budget !== undefined && <p>Budget {event.budget} s</p>}
        {event.code && <pre>{event.code}</pre>}
        {event.event?.type === "delta" && event.event.text && <pre>{event.event.text}</pre>}
        {event.arguments && <pre>{JSON.stringify(event.arguments, null, 2)}</pre>}
        {event.replay_completed === true && <p>Replay resolved</p>}
        {event.exploration && <><p>Exploration {event.exploration.status}</p>
          {event.exploration.completed_checks !== undefined && <p>Completed checks {event.exploration.completed_checks}</p>}
          {event.exploration.logs && <pre>{event.exploration.logs}</pre>}
        </>}
        {event.reason && <p>{event.reason}</p>}
        {event.attempt !== undefined && <p>Attempt {event.attempt}</p>}
        {event.generation_budget !== undefined && <p>Generation budget {event.generation_budget.toFixed(3)} s</p>}
        {event.generation_seconds !== undefined && <p>Generation used {event.generation_seconds.toFixed(3)} s</p>}
        {event.waiting_since !== undefined && <p>Quota wait {Math.max(0, events.slice(index + 1).find(next => next.stage === "quota_probe" || next.stage === "quota_wait_closed")?.wait_seconds ?? Date.now() / 1000 - event.waiting_since).toFixed(1)} s.
          Recovery time unknown. Next check {new Date((event.next_probe_at ?? 0) * 1000).toLocaleTimeString()}.</p>}
        {event.buggy && <><p>Buggy {event.buggy.status}</p><pre>{event.buggy.logs}</pre></>}
        {event.fixed && !event.replays && <><p>Fixed {event.fixed.status}</p><pre>{event.fixed.logs}</pre></>}
        {event.replays?.map((replay, index) => <section key={index}>
          <h3>Fixed Replay {index + 1}: {replay.result.status}</h3>
          <pre>{JSON.stringify(replay.arguments, null, 2)}</pre>
          {replay.reproduction && <p>Buggy recheck {replay.reproduction}</p>}
          {replay.fixed_reproduction && <p>Fixed recheck {replay.fixed_reproduction}</p>}
          {replay.result.logs && <pre>{replay.result.logs}</pre>}
        </section>)}
        {!event.replays && event.reproduction && <p>Buggy recheck {event.reproduction}</p>}
        {!event.replays && event.fixed_reproduction && <p>Fixed recheck {event.fixed_reproduction}</p>}
        {event.metrics && <><p>D {event.metrics.D} / F {event.metrics.F}</p>
          <a href={`/api/runs/${id}/export`}>Download {events[0]?.provider ?? "Mock"} ZIP</a></>}
      </article>)}</Paged>;
      })()}
    </section>
    </>}
    {reconnecting && <p role="status">Reconnecting Live Monitor…</p>}
    {error && <p role="alert">{error}</p>}
    </main>
  </div>;
}

createRoot(document.getElementById("root")!).render(<App />);
