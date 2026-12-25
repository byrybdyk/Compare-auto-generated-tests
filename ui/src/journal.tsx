import {useEffect, useState} from 'react';
import {phaseLabel} from './diagnostics';
import {ru} from './labels';

type Entry = {id: number; stage: string; revision: string | null; phase: string | null; status: string | null};
const filters = {all: 'Все события', findings: 'Находки и перепроверки', execution: 'Исполнение', generation: 'Генерация'};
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
      if (!controller.signal.aborted) setError('Не удалось прочитать страницу журнала.');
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
      if (!controller.signal.aborted) setError('Не удалось прочитать выбранное событие.');
    });
    return () => controller.abort();
  }, [base, open, selected]);

  return <details onToggle={event => setOpen(event.currentTarget.open)}>
    <summary>Первичные события</summary>
    {open && <div>
      <label>Категория событий <select value={filter} onChange={event => {
        setFilter(event.target.value as Filter);
        setCursors([null]);
      }}>{Object.entries(filters).map(([key, label]) => <option value={key} key={key}>{label}</option>)}</select></label>
      {error && <p role="alert">{error}</p>}
      {!page && !error && <p role="status">Загрузка журнала…</p>}
      {page && <>
        <nav aria-label="Страницы первичных событий">
          <button type="button" disabled={before == null} onClick={() => setCursors([null])}>К последним</button>
          <button type="button" disabled={before == null} onClick={() => setCursors(cursors.slice(0, -1))}>Новее</button>
          <button type="button" disabled={page.before === null} onClick={() => setCursors([...cursors, page.before])}>Старше</button>
          <span> Страница {cursors.length} · {page.entries.length} событий</span>
        </nav>
        {page.entries.length === 0 && <p>В этой категории нет событий.</p>}
        <ol>{page.entries.map(entry => <li key={entry.id}>
          <button type="button" aria-expanded={selected === entry.id} onClick={() => {
            setError('');
            setPayload(undefined);
            setSelected(selected === entry.id ? undefined : entry.id);
          }}>{[entry.id, ru(entry.stage), entry.revision && ru(entry.revision), entry.phase && phaseLabel(entry.phase),
            entry.status === 'NOT_RECHECKED' && ['counterexample', 'finding', 'exploration_finding'].includes(entry.stage)
              ? 'Без перепроверки на момент находки' : entry.status && ru(entry.status)].filter(value => value != null).join(' · ')}</button>
          {selected === entry.id && (payload !== undefined ? <>
            <pre>{payload.text}</pre>
            {payload.truncated && <a href={`${base}/${entry.id}`} download={`event-${entry.id}.json`}>Скачать событие целиком</a>}
          </> :
            !error && <p role="status">Загрузка события…</p>)}
        </li>)}</ol>
      </>}
    </div>}
  </details>;
}
