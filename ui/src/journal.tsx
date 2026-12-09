import {useEffect, useState} from 'react';

type Entry = {id: number; stage: string; revision: string | null; phase: string | null; status: string | null};
const filters = {all: 'All events', findings: 'Findings and rechecks', execution: 'Execution', generation: 'Generation'};
type Filter = keyof typeof filters;

export function RunJournal({runId}: {runId: string}) {
  const [open, setOpen] = useState(false);
  const [filter, setFilter] = useState<Filter>('all');
  const [cursors, setCursors] = useState<(number | null)[]>([null]);
  const [page, setPage] = useState<{entries: Entry[]; before: number | null}>();
  const [selected, setSelected] = useState<number>();
  const [payload, setPayload] = useState<{text: string; truncated: boolean}>();
  const [error, setError] = useState('');
  const before = cursors.at(-1);
  const base = `/api/runs/${runId}/events`;

  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    setPage(undefined);
    setSelected(undefined);
    setError('');
    fetch(`${base}?preview=true&kind=${filter}${before == null ? '' : `&before=${before}`}`,
      {signal: controller.signal}).then(response => {
      if (!response.ok) throw new Error();
      return response.json();
    }).then(data => {
      if (!controller.signal.aborted) setPage(data);
    }).catch(() => {
      if (!controller.signal.aborted) setError('Could not read the journal page.');
    });
    return () => controller.abort();
  }, [base, open, before, filter]);

  useEffect(() => {
    setPayload(undefined);
    if (!open || selected === undefined) return;
    const controller = new AbortController();
    fetch(`${base}/${selected}?preview=true`, {signal: controller.signal}).then(response => {
      if (!response.ok) throw new Error();
      return response.json();
    }).then(data => {
      if (!controller.signal.aborted) setPayload({
        text: data.truncated ? data.text : JSON.stringify(JSON.parse(data.text), null, 2),
        truncated: data.truncated,
      });
    }).catch(() => {
      if (!controller.signal.aborted) setError('Could not read the selected event.');
    });
    return () => controller.abort();
  }, [base, open, selected]);

  return <details onToggle={event => setOpen(event.currentTarget.open)}>
    <summary>Primary events</summary>
    {open && <div>
      <label>Event category <select value={filter} onChange={event => {
        setFilter(event.target.value as Filter);
        setCursors([null]);
      }}>{Object.entries(filters).map(([key, label]) => <option value={key} key={key}>{label}</option>)}</select></label>
      {error && <p role="alert">{error}</p>}
      {!page && !error && <p role="status">Loading journal…</p>}
      {page && <>
        <nav aria-label="Primary event pages">
          <button type="button" disabled={before == null} onClick={() => setCursors([null])}>Newest</button>
          <button type="button" disabled={before == null} onClick={() => setCursors(cursors.slice(0, -1))}>Newer</button>
          <button type="button" disabled={page.before === null} onClick={() => setCursors([...cursors, page.before])}>Older</button>
          <span> Page {cursors.length} · {page.entries.length} events</span>
        </nav>
        {page.entries.length === 0 && <p>No events in this category.</p>}
        <ol>{page.entries.map(entry => <li key={entry.id}>
          <button type="button" aria-expanded={selected === entry.id} onClick={() => {
            setError('');
            setPayload(undefined);
            setSelected(selected === entry.id ? undefined : entry.id);
          }}>{[entry.id, entry.stage, entry.revision, entry.phase,
            entry.status === 'NOT_RECHECKED' && ['counterexample', 'finding', 'exploration_finding'].includes(entry.stage)
              ? 'NOT_RECHECKED at discovery' : entry.status].filter(value => value != null).join(' · ')}</button>
          {selected === entry.id && (payload !== undefined ? <>
            <pre>{payload.text}</pre>
            {payload.truncated && <a href={`${base}/${entry.id}`} download={`event-${entry.id}.json`}>Download complete event</a>}
          </> :
            !error && <p role="status">Loading event…</p>)}
        </li>)}</ol>
      </>}
    </div>}
  </details>;
}
