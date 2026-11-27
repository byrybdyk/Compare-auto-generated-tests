import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "./style.css";

type Event = {
  stage: string;
  budget?: number;
  code?: string;
  reason?: string;
  buggy?: {status: string; logs: string};
  fixed?: {status: string; logs: string};
  reproduction?: string;
  fixed_reproduction?: string;
  metrics?: {D: number | string; F: number | string};
};

function App() {
  const [id, setId] = useState(() => new URLSearchParams(location.search).get("run"));
  const [events, setEvents] = useState<Event[]>([]);
  const [error, setError] = useState("");
  const [starting, setStarting] = useState(false);

  useEffect(() => {
    if (!id) return;
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      try {
        const response = await fetch(`/api/runs/${id}`);
        if (!response.ok) throw new Error("Could not read run.");
        const data: {events: Event[]} = await response.json();
        if (!active) return;
        setEvents(data.events);
        if (data.events.at(-1)?.stage !== "completed") timer = setTimeout(poll, 300);
      } catch (failure) {
        if (active) setError(String(failure));
      }
    }
    void poll();
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [id]);

  async function start(defect: string) {
    setStarting(true);
    setError("");
    try {
      const response = await fetch("/api/runs", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({defect}),
      });
      if (!response.ok) throw new Error("Could not start run.");
      const data: {id: string} = await response.json();
      history.replaceState(null, "", `?run=${data.id}`);
      setId(data.id);
      setEvents([]);
    } catch (failure) {
      setError(String(failure));
    } finally {
      setStarting(false);
    }
  }

  return <main>
    <h1>Test Generation Benchmark</h1>
    <p>Method A Â· Mock Provider</p>
    <button disabled={starting} onClick={() => void start("score-fixture")}>Run experiment</button>
    <button disabled={starting} onClick={() => void start("youtube-dl-1")}>Run BugsInPy pilot</button>
    {error && <p role="alert">{error}</p>}
    <section aria-live="polite">
      {events.map((event, index) => <article key={index}>
        <h2>{event.stage}</h2>
        {event.budget !== undefined && <p>Budget {event.budget} s</p>}
        {event.code && <pre>{event.code}</pre>}
        {event.reason && <p>{event.reason}</p>}
        {event.buggy && <><p>Buggy {event.buggy.status}</p><pre>{event.buggy.logs}</pre></>}
        {event.fixed && <><p>Fixed {event.fixed.status}</p><pre>{event.fixed.logs}</pre></>}
        {event.reproduction && <p>Buggy recheck {event.reproduction}</p>}
        {event.fixed_reproduction && <p>Fixed recheck {event.fixed_reproduction}</p>}
        {event.metrics && <><p>D {event.metrics.D} Â· F {event.metrics.F}</p>
          <a href={`/api/runs/${id}/export`}>Download Mock ZIP</a></>}
      </article>)}
    </section>
  </main>;
}

createRoot(document.getElementById("root")!).render(<App />);
