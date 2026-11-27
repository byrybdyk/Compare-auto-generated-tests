import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "./style.css";

type Event = {
  stage: string;
  budget?: number;
  code?: string;
  reason?: string;
  buggy?: {status: string; logs: string};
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

  async function start() {
    setStarting(true);
    setError("");
    try {
      const response = await fetch("/api/runs", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: "{}",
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
    <p>Method A · Mock Provider · Buggy fixture</p>
    <button disabled={starting} onClick={() => void start()}>Run experiment</button>
    {error && <p role="alert">{error}</p>}
    <section aria-live="polite">
      {events.map((event, index) => <article key={index}>
        <h2>{event.stage}</h2>
        {event.budget !== undefined && <p>Budget {event.budget} s</p>}
        {event.code && <pre>{event.code}</pre>}
        {event.reason && <p>{event.reason}</p>}
        {event.buggy && <><p>{event.buggy.status}</p><pre>{event.buggy.logs}</pre></>}
      </article>)}
    </section>
  </main>;
}

createRoot(document.getElementById("root")!).render(<App />);
