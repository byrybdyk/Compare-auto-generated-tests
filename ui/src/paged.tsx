import {useState, type ReactNode} from 'react';

export function Paged({count, label, follow = false, size = 100, initialIndex = 0, children}: {
  count: number;
  label: string;
  follow?: boolean;
  size?: number;
  initialIndex?: number;
  children: (start: number, end: number) => ReactNode;
}) {
  const [selected, setSelected] = useState<number>();
  const pages = Math.ceil(count / size);
  const last = Math.max(0, pages - 1);
  const page = Math.min(selected ?? (follow ? last : Math.floor(initialIndex / size)), last);
  const start = page * size;
  const end = Math.min(start + size, count);
  return <>
    {pages > 1 && <nav aria-label={label}>
      <button type="button" disabled={page === 0} onClick={() => setSelected(0)}>Первая</button>
      {' '}<button type="button" disabled={page === 0} onClick={() => setSelected(page - 1)}>Предыдущая</button>
      {' '}<span>{start + 1}–{end} из {count}</span>{' '}
      <button type="button" disabled={page === last} onClick={() => setSelected(page + 1)}>Следующая</button>
      {' '}<button type="button" disabled={page === last} onClick={() => setSelected(follow ? undefined : last)}>Последняя</button>
    </nav>}
    {children(start, end)}
  </>;
}
