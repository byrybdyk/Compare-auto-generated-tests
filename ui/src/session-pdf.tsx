import {useEffect, useRef, useState} from 'react';

export function SessionPdf({sessionId}: {sessionId: string}) {
  const [preview, setPreview] = useState<string>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const pending = useRef<AbortController>(undefined);
  useEffect(() => () => pending.current?.abort(), []);
  useEffect(() => () => {
    if (preview) URL.revokeObjectURL(preview);
  }, [preview]);

  function save(url: string) {
    const link = document.createElement('a');
    link.href = url;
    link.download = `experiment-${sessionId}.pdf`;
    link.click();
  }

  async function generate(download: boolean) {
    if (download && preview) {
      save(preview);
      return;
    }
    const controller = new AbortController();
    pending.current = controller;
    setBusy(true);
    setError('');
    try {
      const {buildSessionPdf} = await import('./pdf');
      const blob = await buildSessionPdf(sessionId, controller.signal);
      if (controller.signal.aborted) return;
      const url = URL.createObjectURL(blob);
      if (download) {
        save(url);
        setTimeout(() => URL.revokeObjectURL(url), 30000);
      } else {
        setPreview(url);
      }
    } catch {
      if (!controller.signal.aborted) setError('Не удалось сформировать PDF. Повторите попытку.');
    } finally {
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  return <section aria-label="PDF-отчёт">
    <div className="report-summary-actions">
      <button type="button" disabled={busy} aria-expanded={!!preview}
        onClick={() => preview ? setPreview(undefined) : void generate(false)}>
        {preview ? 'Скрыть PDF' : 'Просмотреть PDF'}
      </button>
      <button type="button" disabled={busy} onClick={() => void generate(true)}>Скачать PDF</button>
    </div>
    {busy && <p role="status">Формирование PDF…</p>}
    {error && <p role="alert">{error}</p>}
    {preview && <iframe className="report-summary-frame" src={preview} title="Просмотр PDF-отчёта" />}
  </section>;
}
