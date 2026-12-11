import { useEffect, useState } from "react";

export type Settings = {
  defect?: string;
  scenario?: string;
  provider?: "Mock" | "Codex" | "Ollama";
  budget?: number;
  master_seed?: number;
  queue_order?: 'sequential' | 'randomized';
  generation_profile?: 'technical' | 'pilot' | 'experiment';
  repeats: number;
  requirements: string[];
  methods: string[];
};

export type SessionSummary = {
  id: string;
  run_id: string;
  provider: string;
  created_at: string | null;
  completed: number;
  status: "Queued" | "Running" | "Completed" | "Waiting for quota" | "Waiting for gateway" | "Paused" | "Cancelled" | "Cancelling";
  terminal?: number;
  cancelled_during_execution?: number;
  cancelled_before_start?: number;
  planned: number;
  settings: Settings;
  legacy: boolean;
  metrics: {D: number | string; F: number | string}[];
};

export async function fetchHistory(signal?: AbortSignal): Promise<SessionSummary[]> {
  const response = await fetch("/api/sessions", {signal});
  if (!response.ok) throw new Error("Could not read experiment history.");
  return (await response.json()).sessions;
}

export function ExperimentHistory({view}: {view: "experiments" | "monitor" | "reports"}) {
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [error, setError] = useState("");
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function refresh() {
      try {
        const entries = await fetchHistory(controller.signal);
        if (controller.signal.aborted) return;
        setSessions(entries);
        setLoaded(true);
        if (entries.some(entry => (entry.terminal ?? entry.completed) < entry.planned)) {
          timer = setTimeout(refresh, 700);
        }
      } catch (failure) {
        if (!controller.signal.aborted) setError(String(failure));
      }
    }
    void refresh();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, []);

  const visible = sessions.filter(session => view === "reports" ? (session.terminal ?? session.completed) === session.planned
    : view === "monitor" ? (session.terminal ?? session.completed) < session.planned : true);
  if (error) return <p role="alert">{error}</p>;
  if (!loaded) return <p role="status">Loading experiments</p>;
  if (!visible.length) return <p>No experiments to show.</p>;
  return <div className="history-list">
    {visible.map(session => {
      const finished = (session.terminal ?? session.completed) === session.planned;
      const params = new URLSearchParams({view: finished ? "reports" : "monitor", run: session.run_id});
      if (!session.legacy) params.set("session", session.id);
      return <article key={session.id}>
        <h2>{session.settings.defect === "youtube-dl-1" ? "BugsInPy youtube-dl/1" : "Controlled fixture"}</h2>
        <p className="session-id">{session.id}</p>
        <p>{session.provider} / {session.settings.methods.join(", ")} / {session.settings.requirements.join(", ")}</p>
        {session.created_at && <time dateTime={session.created_at}>{new Date(session.created_at).toLocaleString()}</time>}
        <p>{session.status} / {session.completed} of {session.planned} runs completed</p>
        {!!(session.cancelled_during_execution || session.cancelled_before_start) && <p>
          Cancelled during execution {session.cancelled_during_execution ?? 0}; before start {session.cancelled_before_start ?? 0}
        </p>}
        {session.metrics.length > 0 && <p>Run outcomes: {session.metrics.map(({D, F}) => `D ${D} / F ${F}`).join("; ")}</p>}
        <div className="actions">
          <a href={`?${params}`}>{finished ? "Open report" : "Open monitor"}</a>
          {session.settings.provider !== "Codex" && <a href={`?view=new&copy=${session.id}`}>Copy settings</a>}
        </div>
      </article>;
    })}
  </div>;
}

type Input = "buggy" | "full" | "short";
const inputLabels: Record<Input, string> = {buggy: "Buggy code", full: "Full", short: "Short"};

export function PilotPreview() {
  const [active, setActive] = useState<Input>("buggy");
  const [inputs, setInputs] = useState<Record<Input, string>>();
  const [expanded, setExpanded] = useState(false);
  const [error, setError] = useState("");

  async function toggle() {
    setExpanded(!expanded);
    if (inputs || expanded) return;
    try {
      const response = await fetch("/api/pilot");
      if (!response.ok) throw new Error("Could not read pilot inputs.");
      setInputs(await response.json());
    } catch (failure) {
      setError(String(failure));
    }
  }

  return <section className="preview">
    <button type="button" aria-expanded={expanded} onClick={() => void toggle()}>Preview pilot inputs</button>
    {expanded && (error ? <p role="alert">{error}</p> : inputs ? <>
      <div className="actions" role="tablist" aria-label="Pilot inputs">
        {(Object.keys(inputLabels) as Input[]).map(input =>
          <button key={input} type="button" role="tab" id={`preview-${input}`} aria-selected={active === input}
            aria-controls="pilot-preview" onClick={() => setActive(input)}>{inputLabels[input]}</button>
        )}
      </div>
      <pre role="tabpanel" id="pilot-preview" aria-labelledby={`preview-${active}`} tabIndex={0}>
        <code>{inputs[active]}</code>
      </pre>
    </> : <p role="status">Loading pilot inputs</p>)}
  </section>;
}
