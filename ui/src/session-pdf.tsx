import {useEffect, useRef, useState} from 'react';

export function SessionPdf({sessionId, scientific = false}: {sessionId: string; scientific?: boolean}) {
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
    link.download = `${scientific ? 'scientific' : 'experiment'}-${sessionId}.pdf`;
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
      const buildPdf = scientific ? (await import('./scientific-pdf')).buildScientificPdf
        : (await import('./pdf')).buildSessionPdf;
      const blob = await buildPdf(sessionId, controller.signal);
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

  const label = scientific ? 'научный PDF' : 'PDF';
  return <section aria-label={scientific ? 'Научный PDF-отчёт' : 'PDF-отчёт'}>
    <div className="report-summary-actions">
      <button type="button" disabled={busy} aria-expanded={!!preview}
        onClick={() => preview ? setPreview(undefined) : void generate(false)}>
        {preview ? `Скрыть ${label}` : `Просмотреть ${label}`}
      </button>
      <button type="button" disabled={busy} onClick={() => void generate(true)}>Скачать {label}</button>
    </div>
    {busy && <p role="status">Формирование PDF…</p>}
    {error && <p role="alert">{error}</p>}
    {preview && <iframe className="report-summary-frame" src={preview}
      title={scientific ? 'Просмотр научного PDF-отчёта' : 'Просмотр PDF-отчёта'} />}
  </section>;
}
