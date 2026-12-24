import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { ExperimentHistory, PilotPreview, fetchHistory, type Settings } from "./experiments";
import "./style.css";
import {SessionReport} from './report';
import {SessionPdf} from './session-pdf';
import {ru} from './labels';
import {Paged} from './paged';
import {RunJournal} from './journal';
import {LiveDiagnostics, phaseLabel, revisionLabel, type DiagnosticEvent, type ExecutionDiagnostics, type PropertyStats} from './diagnostics';

type Event = DiagnosticEvent & {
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
  replay_counts?: {completed: number; recorded: number};
  exploration?: {status: string; logs?: string; completed_checks?: number};
  exploration_completed?: boolean;
  reproduction?: string;
  fixed_reproduction?: string;
  metrics?: {D: number | string; F: number | string};
  revision?: string;
  phase?: string;
  property?: PropertyStats & {id: string};
};

type RunSummary = {
  id: string;
  number: number;
  settings: {requirements: string[]; methods?: string[]};
  status: "QUEUED" | "RUNNING" | "COMPLETED" | "WAITING_FOR_QUOTA" | "WAITING_FOR_GATEWAY" | "PAUSED" | "CANCEL_REQUESTED" | "CANCELLED_DURING_EXECUTION" | "CANCELLED_BEFORE_START";
};

type SessionSummary = {planned: number; started: number; completed: number; terminal: number;
  cancelled_before_start: number; cancelled_during_execution: number; intermediate_denominator: number | null;
  cancel_requested_at: string | null; cancel_finished_at: string | null; cancel_reason: string | null;
  cancellation_seconds?: number | null};

const views = {experiments: "Эксперименты", new: "Новый эксперимент", monitor: "Ход выполнения", reports: "Отчёты"} as const;
type View = keyof typeof views;

function currentView(): View {
  const params = new URLSearchParams(location.search);
  const key = params.get("view");
  return key && Object.hasOwn(views, key) ? key as View : params.has("run") ? "monitor" : "new";
}

function App() {
  const [provider, setProvider] = useState<"Mock" | "Ollama" | "Codex">("Codex");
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
  const [masterSeed, setMasterSeed] = useState(86);
  const [queueOrder, setQueueOrder] = useState<'sequential' | 'randomized'>('sequential');
  const [profile, setProfile] = useState<'technical' | 'pilot' | 'experiment'>('experiment');
  const [legacyPilot, setLegacyPilot] = useState(false);
  const [demonstration, setDemonstration] = useState<{
    codex_enabled: boolean; execution_order: string; method_a_execution_order: string; protocol_version: string;
    prompt_version: string; artifact_schema_version: string;
  }>();
  const generation4 = !legacyPilot && provider !== 'Ollama';
  const pilotReady = !generation4 || !!demonstration && (provider === 'Mock' || demonstration.codex_enabled);
  const [method, setMethod] = useState("Both");
  const methods = method === "Both" ? copied?.methods.length === 2 ? copied.methods : ["A", "C"] : [method];
  const demoOrder = demonstration && (methods.includes('C')
    ? copied?.execution_order ?? demonstration.execution_order
    : demonstration.method_a_execution_order);
  const [requirements, setRequirements] = useState("Both");
  const variants = requirements === "Both" ? copied?.requirements.length === 2 ? copied.requirements : ["Full", "Short"] : [requirements];
  const runCount = repeats * variants.length * methods.length;
  const valid = Number.isInteger(repeats) && repeats >= 1 && (generation4 || Number.isFinite(budget) && budget > 0)
    && (provider === 'Mock' && !generation4 || Number.isInteger(masterSeed) && masterSeed >= 0 && masterSeed <= 2147483647);
  const [id, setId] = useState(() => new URLSearchParams(location.search).get("run"));
  const [events, setEvents] = useState<Event[]>([]);
  const [diagnostics, setDiagnostics] = useState<ExecutionDiagnostics | null>();
  const [reconnecting, setReconnecting] = useState(false);
  const [error, setError] = useState("");
  const [starting, setStarting] = useState(false);

  useEffect(() => {
    if (view !== 'new') return;
    const request = new AbortController();
    fetch('/api/ui-demonstration', {signal: request.signal}).then(response => {
      if (!response.ok) throw new Error();
      return response.json();
    }).then(data => {
      if (!request.signal.aborted) setDemonstration(data);
    }).catch(() => {
      if (!request.signal.aborted) setDemonstration(undefined);
    });
    return () => request.abort();
  }, [view]);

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
      if (!settings) throw new Error("Настройки эксперимента не найдены.");
      setBudget(settings.budget ?? 120);
      setMasterSeed(settings.master_seed ?? 86);
      setQueueOrder(settings.queue_order ?? 'sequential');
      setProfile(settings.generation_profile ?? 'experiment');
      if (settings.provider === "Codex") throw new Error("Копирование настроек архивной сессии Codex недоступно.");
      setProvider(settings.provider ?? "Mock");
      setScenario(settings.scenario ?? "success");
      setRepeats(settings.repeats);
      setMethod(settings.methods.length > 1 ? "Both" : settings.methods[0]);
      setRequirements(settings.requirements.length > 1 ? "Both" : settings.requirements[0]);
      setCopied({...settings, defect: settings.defect ?? "score-fixture"});
      setLegacyPilot(!settings.execution_order);
    }).catch(failure => {
      if (!controller.signal.aborted) setError(String(failure));
    });
    return () => controller.abort();
  }, []);
  useEffect(() => {
    if (!id || view !== "monitor") return;
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    let updateTimer: ReturnType<typeof setTimeout> | undefined;
    let diagnosticsTimer: ReturnType<typeof setTimeout> | undefined;
    let source: EventSource | undefined;
    const controller = new AbortController();
    let first: {id: number; event: Event} | undefined;
    const timeline = new Map<number, Event>();
    const signals = new Map<string, {id: number; event: Event}>();
    const properties = new Map<string, {id: number; event: Event}>();
    let cursor = 0;
    let diagnosticsCursor = 0;
    let requestedDiagnosticsCursor = 0;
    let diagnosticsPending = false;
    let loaded = false;
    setEvents([]);
    setDiagnostics(undefined);
    function ingest(entry: {id: number; event: Event}) {
      const {id, event} = entry;
      first ??= entry;
      if (['generation', 'attempt_started', 'artifact_saved', 'generation_stopped', 'phase_started',
        'phase_result', 'transfer_incompatible', 'technical_reexecution', 'outcome_checkpoint',
        'provider_paused', 'gateway_recovery', 'completed'].includes(event.stage)) {
        signals.set(JSON.stringify([event.stage, event.revision]), entry);
      }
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
      for (const {id, event} of [...properties.values(), ...signals.values()]) entries.set(id, event);
      setEvents([...entries].sort(([left], [right]) => left - right).map(([, event]) => event));
    };
    const monitorUrl = `/api/runs/${encodeURIComponent(id)}/monitor`;
    const refreshDiagnostics = () => {
      if (!active || diagnosticsPending || diagnosticsTimer !== undefined || diagnosticsCursor >= requestedDiagnosticsCursor) return;
      diagnosticsTimer = setTimeout(async () => {
        diagnosticsTimer = undefined;
        diagnosticsPending = true;
        try {
          const response = await fetch(`${monitorUrl}?diagnostics_only=true`, {signal: controller.signal});
          if (!response.ok) throw new Error();
          const data: {cursor: number; diagnostics: ExecutionDiagnostics | null} = await response.json();
          if (active) {
            setDiagnostics(data.diagnostics);
            diagnosticsCursor = data.cursor;
          }
        } catch {
          // A temporary disconnect remains eligible for refresh while the monitor is open.
        } finally {
          diagnosticsPending = false;
          refreshDiagnostics();
        }
      }, 1000);
    };
    async function reconnect() {
      try {
        source?.close();
        if (!loaded) {
          const response = await fetch(`${monitorUrl}?compact=true`, {signal: controller.signal});
          if (!response.ok) throw new Error("Не удалось прочитать данные прогона.");
          const data: {entries: {id: number; event: Event}[]; cursor: number; terminal: boolean;
            diagnostics: ExecutionDiagnostics | null} = await response.json();
          if (!active) return;
          for (const entry of data.entries) ingest(entry);
          cursor = data.cursor;
          diagnosticsCursor = data.cursor;
          setDiagnostics(data.diagnostics);
          loaded = true;
          setReconnecting(false);
          update();
          if (data.terminal) return;
        }
        source = new EventSource(`/api/runs/${id}/stream?monitor_only=true&compact=true&after=${cursor}`);
        source.onopen = () => { if (active) setReconnecting(false); };
        source.onmessage = message => {
          if (!active) return;
          try {
            const entry: {id: number; event: Event} = JSON.parse(message.data);
            if (entry.id <= cursor) return;
            ingest(entry);
            cursor = entry.id;
            if (['phase_started', 'phase_result', 'phase_skipped', 'generation_stopped', 'early_recheck', 'completed']
                .includes(entry.event.stage) && first?.event.settings?.execution_order) {
              requestedDiagnosticsCursor = cursor;
              refreshDiagnostics();
            }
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
      if (diagnosticsTimer !== undefined) clearTimeout(diagnosticsTimer);
    };
  }, [id, view]);

  useEffect(() => {
    if (!sessionId) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function pollSession() {
      try {
        const response = await fetch(`/api/sessions/${sessionId}`, {signal: controller.signal});
        if (!response.ok) throw new Error("Не удалось прочитать данные сессии.");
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
    const demo = defect === 'youtube-dl-1' && generation4 ? demonstration : undefined;
    if (defect === 'youtube-dl-1' && !pilotReady) return;
    setStarting(true);
    setError("");
    try {
      const response = await fetch("/api/runs", {
        method: "POST",
        headers: {"Content-Type": "application/json",
          ...(demo ? {"X-Benchmark-Intent": "generation-4-ui-demonstration"} : {})},
        body: JSON.stringify(defect === "score-fixture"
          ? {defect, budget: copied?.budget, scenario}
          : {defect, budget: demo ? 120 : budget, repeats, requirements: variants, methods, provider,
             ...(provider !== 'Mock' ? {master_seed: masterSeed, queue_order: queueOrder, generation_profile: profile} : {}),
             ...(demo ? {execution_order: demoOrder, generation_profile: 'technical',
               master_seed: masterSeed, queue_order: queueOrder} : {}),
             scenario: provider === "Mock" ? scenario : undefined}),
      });
      if (!response.ok) {
        const detail = response.status === 503 ? (await response.json()).detail : undefined;
        if (provider !== "Mock" && typeof detail === "string" && /^[A-Z_]+$/.test(detail)) {
          recordProviderStatus(provider, false, detail);
          return;
        }
        throw new Error(typeof detail === "string" ? detail : "Не удалось запустить прогон.");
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
      AUTH_REQUIRED: "Войдите в ChatGPT через сервис генерации WSL.",
      MODEL_MISMATCH: "GPT-6.2 Sol недоступна для этого аккаунта ChatGPT.",
      READINESS_BUSY: "Проверка Codex занята. Попробуйте ещё раз.",
    };
    let message: string;
    if (ready) {
      message = model ? `Подключено ${model}` : "Готово";
    } else if (target === "Ollama") {
      message = reason ? `Ollama недоступна: ${reason}` : "Ollama недоступна";
    } else {
      const code = reason ?? "SERVICE_UNAVAILABLE";
      message = codexReasons[code] ?? (code === "SERVICE_UNAVAILABLE"
        ? "Сервис генерации WSL недоступен." : `Codex недоступен: ${code}`);
    }
    setProviderStatuses(previous => ({...previous, [target]: {message, ready}}));
  }

  return <div className="layout">
    <aside aria-label="Боковая панель">
      <p className="brand">Стенд генерации тестов</p>
      <nav aria-label="Навигация по экспериментам">
        {(Object.entries(views) as [View, string][]).map(([key, title]) =>
          <a key={key} href={`?view=${key}`} aria-current={key === view ? "page" : undefined}>{title}</a>
        )}
      </nav>
      <button onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>
        {theme === "dark" ? "Светлая тема" : "Тёмная тема"}
      </button>
    </aside>
    <main>
    <h1>{views[view]}</h1>
    {view === "new" && <>
    <fieldset>
      <legend>Настройки пилота BugsInPy</legend>
      {provider !== 'Ollama' && <><label htmlFor="pilot-protocol">Протокол пилота</label>
      <select id="pilot-protocol" value={legacyPilot ? 'legacy' : 'demo'}
        onChange={event => setLegacyPilot(event.target.value === 'legacy')}>
        <option value="demo">Демонстрация generation-4</option>
        <option value="legacy">Совместимый пилот</option>
      </select></>}
      {generation4 ? <p role="status">{demonstration
        ? `${demoOrder} · ${demonstration.protocol_version} · промпты ${demonstration.prompt_version} · схема ${demonstration.artifact_schema_version}`
        : 'Версии демонстрационного протокола недоступны.'}
        {' · Техническая демонстрация вне научной выборки.'}
        {demonstration && methods.length > 1 && demoOrder !== demonstration.method_a_execution_order &&
          ` Метод A · ${demonstration.method_a_execution_order}.`}
        {provider === 'Codex' && demonstration && !demonstration.codex_enabled &&
          ' Для Codex включите BENCHMARK_CODEX_UI_DEMONSTRATION при запуске стенда.'}</p>
        : <p>{provider === 'Ollama' ? 'generation-2 · промпты universal-2 · схема checks-2 · execution-2'
          : provider === 'Mock' ? 'Mock · совместимый пилот с подготовленным тестом'
          : 'generation-3 · промпты universal-3 · схема checks-3 · execution-3'}</p>}
      <label htmlFor="provider">Провайдер</label>
      <select id="provider" value={provider}
        onChange={event => {
          setProvider(event.target.value === "Codex" ? "Codex" : event.target.value === "Ollama" ? "Ollama" : "Mock");
          setCodexLogin(undefined);
        }}>
        <option>Mock</option><option value="Ollama">Ollama</option><option>Codex</option>
      </select>
      {provider === "Mock" && <><p role="status">Готово</p><label htmlFor="mock-scenario">Сценарий Mock</label><select id="mock-scenario" value={scenario} onChange={event => setScenario(event.target.value)}>
        <option value="success">Успешная генерация</option><option value="quota_recover">Квота восстанавливается</option>
        <option value="network_error">Ошибка сети</option><option value="authorization_error">Требуется вход</option>
        <option value="unknown_error">Неизвестная ошибка провайдера</option><option value="incomplete">Неполный ответ</option>
        <option value="local_unavailable">Локальный сервис недоступен</option><option value="timeout">Время истекло</option>
        <option value="invalid">Некорректная генерация</option><option value="fixed_false_positive">Ложное срабатывание на Fixed</option>
      </select></>}
      {provider !== "Mock" && <>
        <label>Начальное значение (seed) <input type="number" min="0" max="2147483647" step="1" value={masterSeed}
          onChange={event => setMasterSeed(event.target.valueAsNumber)} /></label>
        <label htmlFor="queue-order">Порядок очереди</label> <select id="queue-order" value={queueOrder}
          onChange={event => setQueueOrder(event.target.value === 'randomized' ? 'randomized' : 'sequential')}>
          <option value="sequential">Последовательный</option><option value="randomized">Случайный</option>
        </select>
        <label htmlFor="generation-profile">Профиль генерации</label> <select id="generation-profile"
          value={generation4 ? 'technical' : profile} disabled={generation4}
          onChange={event => setProfile(event.target.value === 'technical' || event.target.value === 'pilot'
            ? event.target.value : 'experiment')}>
          <option value="experiment">Эксперимент</option><option value="pilot">Пилот</option>
          <option value="technical">Детерминированная техническая проверка</option>
        </select>
      </>}
      {provider === "Ollama" && <>
        <p>qwen2.5-coder:3b / Q4_K_M / контекст 4096</p>
        <button type="button" onClick={async () => {
          try {
            const response = await fetch("/api/providers/ollama");
            if (!response.ok) throw new Error();
            const status = await response.json();
            recordProviderStatus("Ollama", status.ready, status.reason, `${status.model} / ${status.digest}`);
          } catch { recordProviderStatus("Ollama", false); }
        }}>Проверить подключение Ollama</button>
        <p role="status">{providerStatus?.message ?? "Подключение ещё не проверено"}</p>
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
        }}>Проверить подключение Codex</button>
        <p role="status">{providerStatus?.message ?? "Подключение ещё не проверено"}</p>
        {!codexLogin && <button type="button" disabled={startingCodexLogin} onClick={async () => {
          setStartingCodexLogin(true);
          try {
            const response = await fetch("/api/providers/codex/login", {
              method: "POST", headers: {"X-Benchmark-Intent": "chatgpt-device-login"},
            });
            if (!response.ok) throw new Error();
            setCodexLogin(await response.json());
          } catch {
            setError("Не удалось начать вход в ChatGPT.");
          } finally {
            setStartingCodexLogin(false);
          }
        }}>Войти в ChatGPT</button>}
        {codexLogin && <p>
          <a href={codexLogin.url} target="_blank" rel="noreferrer">Открыть страницу входа ChatGPT</a>{" "}
          и введите <code>{codexLogin.user_code}</code>. Затем проверьте подключение ещё раз.
          {" "}<button type="button" onClick={() => setCodexLogin(undefined)}>Убрать истёкший код</button>
        </p>}
      </>}
      <label htmlFor="method">Метод</label> <select id="method" value={method} onChange={event => setMethod(event.target.value)}>
        <option>A</option><option>C</option><option value="Both">A и C</option>
      </select>
      <label>Бюджет прогона T (секунды) <input type="number" min="0.1" step="any" value={generation4 ? 120 : budget}
        disabled={generation4} onChange={event => setBudget(Number(event.target.value))} /></label>
      <label>Независимые прогоны <input type="number" min="1" value={repeats} onChange={event => setRepeats(Number(event.target.value))} /></label>
      <label htmlFor="requirements-variant">Требования</label> <select id="requirements-variant" value={requirements} onChange={event => setRequirements(event.target.value)}>
        <option value="Full">Полные</option><option value="Short">Краткие</option><option value="Both">Оба варианта</option>
      </select>
      {valid && <p>Запланировано прогонов: {runCount}. Оценка учтённого времени до {runCount * 2 * (generation4 ? 120 : budget)} с (N × 2T) при непрерывном выполнении.
        Подготовка окружения, ожидание квоты и прерванные попытки учитываются отдельно.</p>}
    </fieldset>
    <PilotPreview />
    <div className="actions">
    {provider === "Mock" && (copyDefect === undefined || copyDefect === "score-fixture") ?
      <button disabled={starting} onClick={() => void start("score-fixture")}>Запустить контрольный тест</button> : null}
    {copyDefect !== "score-fixture" &&
      <button disabled={starting || !valid || !pilotReady || providerStatus?.ready === false || generation4 && provider === 'Mock' && scenario !== 'success'}
        onClick={() => void start("youtube-dl-1")}>Запустить пилот BugsInPy</button>}
    </div>
    </>}
    {(view === "experiments" || ((view === "reports" || view === "monitor") && !id)) &&
      <ExperimentHistory view={view} />}
    {(view === "reports" || view === "monitor") && id && <>
    {sessionId && <>
      <p><strong>ID эксперимента</strong> <code className="session-id">{sessionId}</code></p>
      <SessionPdf key={sessionId} sessionId={sessionId} />
    </>}
    {runs.length > 0 && <section aria-label="Очередь прогонов">
      {sessionSummary && <>
        <p>Начато {sessionSummary.started} / {sessionSummary.planned}. Завершено {sessionSummary.completed};
          Отменено во время выполнения {sessionSummary.cancelled_during_execution}. До запуска {sessionSummary.cancelled_before_start}.
          Знаменатель промежуточного отчёта {sessionSummary.intermediate_denominator ?? "Не применимо"}.</p>
        {sessionSummary.cancel_requested_at && <p>
          {sessionSummary.cancel_finished_at ? "Отменено" : "Запрошена отмена"}: {sessionSummary.cancel_reason} · {sessionSummary.cancel_requested_at}
          {sessionSummary.cancellation_seconds != null && `. Очистка ${sessionSummary.cancellation_seconds.toFixed(3)} s`}
        </p>}
        {sessionSummary.terminal < sessionSummary.planned && <button type="button" onClick={async () => {
          const response = await fetch(`/api/sessions/${sessionId}/cancel`, {
            method: "POST", headers: {"X-Benchmark-Intent": "cancel-session"},
          });
          if (!response.ok) setError("Не удалось отменить сессию.");
        }}>{sessionSummary.cancel_requested_at ? "Повторить очистку после отмены" : "Отменить сессию"}</button>}
        <a href={`/api/sessions/${sessionId}/export`}>Скачать ZIP сессии</a>
      </>}
      <p>{runs.find(run => run.status === "RUNNING")?.number
        ? `Выполняется прогон ${runs.find(run => run.status === "RUNNING")?.number} из ${runs.length}`
        : `${runs.filter(run => run.status === "COMPLETED").length} из ${runs.length} завершено`}</p>
      <ol>{runs.map(run => <li key={run.id}>
        <button aria-current={run.id === id} onClick={() => selectRun(run.id, sessionId)}>
          Прогон {run.number} / {run.settings.methods?.[0] ?? "A"} / {ru(run.settings.requirements[0])} / {ru(run.status)}
        </button>
      </li>)}</ol>
      {sessionId && (view === 'reports'
        ? <SessionReport sessionId={sessionId} selectedRunId={id} />
        : <a href={`/?view=reports&session=${sessionId}&run=${id}`}>Открыть отчёт сессии</a>)}
    </section>}

    {view === "monitor" && <>
    <LiveDiagnostics events={events} runId={id ?? ''} summary={diagnostics} queueStatus={runs.find(run => run.id === id)?.status} />
    <RunJournal key={id} runId={id} />
    <section aria-live="polite">
      {(events.at(-1)?.stage === "provider_paused" || events.at(-1)?.reason === "GATEWAY_RETRIES_EXHAUSTED") && <button type="button" onClick={async () => {
        const response = await fetch(`/api/runs/${id}/resume-generation`, {
          method: "POST", headers: {"X-Benchmark-Intent": "resume-generation"},
        });
        if (!response.ok) setError("Не удалось возобновить работу провайдера.");
      }}>Повторить в пределах оставшегося бюджета</button>}
      {events[0]?.settings?.provenance?.model && <p>
        Модель {events[0].settings.provenance.model} / хеш {events[0].settings.provenance.digest}
        {" / "}{events[0].settings.provenance.prompt_version}
      </p>}
      {(() => {
        const timeline = events.flatMap((event, index) =>
          ["property_progress", "check_result"].includes(event.stage) ? [] : [{event, index}]);
        return <Paged key={id} count={timeline.length} label="Страницы событий" follow>{(start, end) =>
          timeline.slice(start, end).map(({event, index}) => <article key={index}>
        <h2>{ru(event.stage)}</h2>
        {event.phase && event.stage !== 'recheck' && <p>{revisionLabel(event.revision)} / {phaseLabel(event.phase)}
          {event.result?.status && ` · ${ru(event.result.status)}`}
          {event.result?.stop_reason && ` · ${ru(event.result.stop_reason)}`}</p>}
        {event.budget !== undefined && <p>Бюджет {event.budget} с</p>}
        {event.code && <pre>{event.code}</pre>}
        {event.event?.type === "delta" && event.event.text && <pre>{event.event.text}</pre>}
        {event.arguments && <pre>{JSON.stringify(event.arguments, null, 2)}</pre>}
        {event.replay_completed === true && <p>Повторное исполнение завершено</p>}
        {event.replay_counts && !event.replays && <p>Повторное исполнение на Fixed · {event.replay_counts.completed} / {event.replay_counts.recorded} с результатом</p>}
        {event.exploration && <><p >Исследование {ru(event.exploration.status)}</p>
          {event.exploration.completed_checks !== undefined && <p>Завершённые проверки {event.exploration.completed_checks}</p>}
          {event.exploration.logs && <pre>{event.exploration.logs}</pre>}
        </>}
        {event.reason && <p>{ru(event.reason)}</p>}
        {event.attempt !== undefined && <p>Попытка {event.attempt}</p>}
        {event.generation_budget !== undefined && <p>Бюджет генерации {event.generation_budget.toFixed(3)} s</p>}
        {event.generation_seconds !== undefined && <p>Время генерации {event.generation_seconds.toFixed(3)} s</p>}
        {event.waiting_since !== undefined && <p>Ожидание квоты {Math.max(0, events.slice(index + 1).find(next => next.stage === "quota_probe" || next.stage === "quota_wait_closed")?.wait_seconds ?? Date.now() / 1000 - event.waiting_since).toFixed(1)} s.
          Время восстановления неизвестно. Следующая проверка {new Date((event.next_probe_at ?? 0) * 1000).toLocaleTimeString()}.</p>}
        {event.buggy && <><p>Buggy {ru(event.buggy.status)}</p><pre>{event.buggy.logs}</pre></>}
        {event.fixed && !event.replays && <><p>Fixed {ru(event.fixed.status)}</p><pre>{event.fixed.logs}</pre></>}
        {event.replays?.map((replay, index) => <section key={index}>
          <h3>Повторное исполнение на Fixed {index + 1} · {ru(replay.result.status)}</h3>
          <pre>{JSON.stringify(replay.arguments, null, 2)}</pre>
          {replay.reproduction && <p>Перепроверка на Buggy {ru(replay.reproduction)}</p>}
          {replay.fixed_reproduction && <p>Перепроверка на Fixed {ru(replay.fixed_reproduction)}</p>}
          {replay.result.logs && <pre>{replay.result.logs}</pre>}
        </section>)}
        {!event.replays && event.reproduction && <p>{revisionLabel(event.revision ?? 'buggy')} · перепроверка {ru(event.reproduction)}</p>}
        {!event.replays && event.fixed_reproduction && <p>Перепроверка на Fixed {ru(event.fixed_reproduction)}</p>}
        {event.metrics && <><p>D {event.metrics.D} / F {event.metrics.F}</p>
          <a href={`/api/runs/${id}/export`}>Скачать {events[0]?.provider ?? "Mock"} ZIP</a></>}
      </article>)}</Paged>;
      })()}
    </section>
    </>}
    </>}
    {view === "monitor" && reconnecting && <p role="status">Восстанавливаем соединение с журналом…</p>}
    {error && <p role="alert">{error}</p>}
    </main>
  </div>;
}

createRoot(document.getElementById("root")!).render(<App />);
