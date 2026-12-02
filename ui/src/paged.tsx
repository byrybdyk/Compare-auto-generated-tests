import {useState, type ReactNode} from 'react';

const pageSize = 100;

export function Paged({count, label, follow = false, children}: {
  count: number;
  label: string;
  follow?: boolean;
  children: (start: number, end: number) => ReactNode;
}) {
  const [selected, setSelected] = useState<number>();
  const pages = Math.ceil(count / pageSize);
  const last = Math.max(0, pages - 1);
  const page = Math.min(selected ?? (follow ? last : 0), last);
  const start = page * pageSize;
  const end = Math.min(start + pageSize, count);
  return <>
    {pages > 1 && <nav aria-label={label}>
      <button type="button" disabled={page === 0} onClick={() => setSelected(0)}>First</button>
      {' '}<button type="button" disabled={page === 0} onClick={() => setSelected(page - 1)}>Previous</button>
      {' '}<span>{start + 1}–{end} of {count}</span>{' '}
      <button type="button" disabled={page === last} onClick={() => setSelected(page + 1)}>Next</button>
      {' '}<button type="button" disabled={page === last} onClick={() => setSelected(follow ? undefined : last)}>Last</button>
    </nav>}
    {children(start, end)}
  </>;
}
