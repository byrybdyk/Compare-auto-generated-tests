"""Read-only presentation of one completed generation-4 session."""
import argparse
import ast
from collections import Counter, defaultdict
from datetime import datetime
from difflib import unified_diff
from html import escape
import io
import json
import keyword
from pathlib import Path
import tokenize
from zipfile import ZipFile

from app.reporting import build_report
from app.protocol_v2 import ACCUMULATED_PROTOCOL
from app.technical_execution import replay_input_key

MISSING = 'Нет записи'
REVISIONS = ('buggy', 'fixed')
CELLS = [(method, requirements) for method in ('A', 'C') for requirements in ('Full', 'Short')]
REQUIREMENTS = {'Full': 'Полные', 'Short': 'Краткие'}
PHASES = {'evaluate': 'Проверка', 'search': 'Поиск', 'recheck': 'Перепроверка',
          'replay': 'Повторное исполнение', 'explore': 'Исследование', 'explore_recheck': 'Перепроверка исследования'}
FINDINGS = {'finding', 'counterexample', 'exploration_finding'}
REVIEWED_SESSION = '5cc3460270424750ad7810c4e6125d4d'
REVIEWED_CASE = '47-case-sensitive-key'
ADMISSION_DEFECTS = {
    'intervals': 'Buggy сохраняет пустые диапазоны, в том числе после отсечения, и оставляет смежные диапазоны раздельными.',
    'reservations': 'Buggy отклоняет заявку, которая точно исчерпывает запас, и в нестрогом режиме '
                    'останавливается на недопустимой заявке.',
}


def value(item):
    return escape(str(item)) if item is not None else MISSING


def seconds(item):
    return f'{item:.3f} с' if item is not None else MISSING


def pre(text):
    return f'<pre>{escape(text)}</pre>' if text is not None else f'<p>{MISSING}</p>'


def python_source(source):
    if not source:
        return pre(None)
    lines = source.splitlines(keepends=True)
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line))
    chunks, end = [], 0
    try:
        for token in tokenize.generate_tokens(io.StringIO(source).readline):
            token_class = {tokenize.COMMENT: 'comment', tokenize.STRING: 'string',
                           tokenize.NUMBER: 'number'}.get(token.type)
            if token.type == tokenize.NAME and keyword.iskeyword(token.string):
                token_class = 'keyword'
            if token_class:
                start = offsets[token.start[0] - 1] + token.start[1]
                chunks.append(escape(source[end:start]))
                chunks.append(f'<span class="{token_class}">{escape(token.string)}</span>')
                end = offsets[token.end[0] - 1] + token.end[1]
    except (tokenize.TokenError, SyntaxError):
        return pre(source)
    chunks.append(escape(source[end:]))
    return '<pre><code>' + ''.join(chunks) + '</code></pre>'


def oracle_source(source):
    try:
        tree = ast.parse(source or '')
    except (ValueError, SyntaxError):
        return {}
    return {node.name: ast.get_source_segment(source, node) for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}


def details(title, body):
    return f'<details><summary>{escape(title)}</summary>{body}</details>'


def table(head, rows):
    return ('<table><thead><tr>' + ''.join(f'<th scope="col">{escape(label)}</th>' for label in head)
            + '</tr></thead><tbody>'
            + ''.join('<tr>' + ''.join(f'<td>{cell}</td>' for cell in row) + '</tr>' for row in rows)
            + '</tbody></table>')


def event_key(event, case_id):
    return (event.get('artifact_sha256'), replay_input_key(case_id, event['input']))


def timestamp(text):
    try:
        parsed = datetime.fromisoformat(text)
        return parsed.timestamp() if parsed.tzinfo else None
    except (ValueError, TypeError):
        return None


def collect(run, events, reviewed):
    context, source = {}, None
    total_findings = Counter()
    timeline = defaultdict(Counter)
    phase_starts = {}
    base = None
    sample = {}
    sample_counts = Counter()
    skipped = Counter()
    for index, event in enumerate(events):
        stage = event['stage']
        revision = event.get('revision')
        if stage == 'context':
            context = event
        elif stage == 'artifact_saved':
            source = event.get('code')
        elif stage == 'phase_skipped':
            skipped[revision, event.get('phase'), event['result'].get('stop_reason')] += 1
        elif stage == 'phase_started':
            start = timestamp(event.get('at'))
            if start is not None:
                if base is None:
                    base = start
                if event.get('delivery_id'):
                    phase_starts[event['delivery_id']] = start
        elif stage in FINDINGS and revision in REVISIONS:
            total_findings[revision] += 1
            start = phase_starts.get(event.get('delivery_id'))
            elapsed = event.get('elapsed_ms')
            if start is not None and isinstance(elapsed, (int, float)):
                timeline[revision][max(0, int(start - base + elapsed / 1000))] += 1
            if 'input' in event and event.get('case_id'):
                key = event_key(event, event['case_id'])
                curated = reviewed and event['case_id'] == REVIEWED_CASE and event.get('oracle') == 'o47'
                if key not in sample and (sample_counts[revision] < 4 or curated):
                    sample[key] = {'finding': event, 'event_index': index, 'outcomes': defaultdict(set), 'actual': {}}
                    sample_counts[revision] += 1

    def outcome(case, identity, revision, phase, status):
        if case.get('input') is None or identity is None or status is None:
            return
        saved = sample.get(event_key(case, identity))
        if saved is not None:
            saved['outcomes'][revision, phase].add(status)
            for key in ('actual', 'observed_result', 'return_value'):
                if key in case:
                    saved['actual'][revision] = case[key]
                    break

    by_id = {(item['finding'].get('artifact_sha256'), item['finding'].get('counterexample_id')): item
             for item in sample.values() if item['finding'].get('counterexample_id')}

    for event in events:
        stage, revision, phase = event['stage'], event.get('revision'), event.get('phase')
        if stage == 'recheck':
            outcome(event, event.get('case_id'), revision, 'Recheck', event.get('reproduction'))
        elif stage == 'early_recheck':
            saved = by_id.get((event.get('artifact_sha256'), event.get('counterexample_id')))
            status = event['result'].get('status')
            if saved is not None and status is not None:
                saved['outcomes'][revision, 'Early Recheck execution'].add(status)
        elif stage == 'check_result':
            case = event['result']
            outcome({**case, 'artifact_sha256': event.get('artifact_sha256')},
                    case.get('id'), revision, phase, case.get('status'))
        elif stage == 'phase_result' and event.get('selection'):
            case = event['selection']
            label = 'Replay' if phase == 'replay' else 'Repeat execution'
            outcome({**case, 'artifact_sha256': event.get('artifact_sha256')},
                    case.get('id'), revision, label, event['result'].get('status'))
    phases = [{**{key: entry.get(key) for key in ('revision', 'phase')},
               'result': {key: entry['result'].get(key) for key in
                          ('status', 'stop_reason', 'duration', 'counters', 'completed_checks')}}
              for entry in run['phases'] if entry.get('revision') and entry.get('phase')]
    return {'context': context, 'source': source, 'findings': total_findings, 'phases': phases,
            'timeline': timeline, 'sample': list(sample.values()), 'skipped': skipped}


def timeline_chart(run):
    records, bins = run['findings'], run['timeline']
    timed = sum(sum(series.values()) for series in bins.values())
    if not timed:
        return '<p>Нет находок с сохранённым временем.</p>'
    last = max(second for series in bins.values() for second in series) + 1
    peak = max(sum(series.values()) for series in bins.values())
    lines = []
    for revision, series in bins.items():
        count = 0
        points = ['45,124']
        for second, delta in sorted(series.items()):
            x = 45 + 385 * (second + 1) / last
            points += [f'{x:.2f},{124 - 100 * count / peak:.2f}',
                       f'{x:.2f},{124 - 100 * (count + delta) / peak:.2f}']
            count += delta
        points.append(f'430,{124 - 100 * count / peak:.2f}')
        lines.append(f'<polyline class="{revision}" points="{" ".join(points)}"/>')
    legend = ' · '.join(f'{revision.title()} {sum(bins[revision].values())}' for revision in REVISIONS if revision in bins)
    return (f'<figure><svg viewBox="0 0 450 155" role="img" aria-label="Накопление записанных находок">'
            f'<path d="M45 24V124H430" class="axis"/><text x="0" y="27">{peak}</text>'
            f'<text x="40" y="145">0 с</text><text x="430" y="145" text-anchor="end">{last} с</text>'
            + ''.join(lines) + f'</svg><figcaption>{legend} · {timed}/{sum(records.values())} событий с отметками времени. '
            'Секунды от начала первого этапа исполнения, интервал группировки 1 с.</figcaption></figure>')


def timing(run):
    budget = run.get('execution_budget', {})
    generation = run.get('generation_seconds')
    phases = defaultdict(list)
    for entry in run['phases']:
        revision, phase = entry.get('revision'), entry.get('phase')
        if revision and phase:
            phases[revision.title(), phase].append(entry['result'])
    rows = [('Генерация', generation, 'Учтённое время генерации')]
    for (revision, phase), results in phases.items():
        durations = [item.get('duration') for item in results]
        statuses = Counter(' / '.join(filter(None, (item.get('status'), item.get('stop_reason'))))
                           or MISSING for item in results)
        rows.append((f'{revision} · {PHASES.get(phase, phase)}',
                     sum(durations) if all(t is not None for t in durations) else None,
                     ', '.join(f'{label} × {count}' for label, count in statuses.items())))
    t = run['settings'].get('budget')
    scale = max([v for v in [t, *(time for _, time, _ in rows)] if v is not None], default=0)
    return (f'<p><b>T</b> {seconds(t)} · <b>T−G на ревизию</b> {seconds(budget.get("available_per_revision"))}</p>'
            '<p>Учтённые длительности этапов. Ранняя перепроверка может входить во время проверки, поиска или исследования.</p>'
            + table(('Этап', 'Время', 'Записанный результат'),
                    [(escape(label), (f'<meter aria-label="Длительность: {escape(label)}" max="{scale}" value="{duration}"></meter> '
                                      if scale and duration is not None else '') + seconds(duration), escape(outcome))
                     for label, duration, outcome in rows]))


def cards(run, reviewed):
    oracles = oracle_source(run['source'])
    cards = []
    for item in run['sample']:
        event, outcomes = item['finding'], item['outcomes']
        identity = event['case_id']
        oracle = event.get('oracle')
        review = ''
        actual = dict(item['actual'])
        if reviewed_false_positive(item, reviewed):
            review = ('<p class="review"><b>Проверенное ложное срабатывание.</b> Сохранённый оракул ожидает A = 2. '
                      'Значение на Fixed взято из ручного аудита #44.</p>')
            actual['fixed'] = {'A': 1, 'a': 0}
        rows = []
        for revision in REVISIONS:
            checks = [f'{PHASES.get(phase, phase)}: {", ".join(sorted(statuses))}'
                      for (which, phase), statuses in outcomes.items() if which == revision and statuses]
            rows.append((revision.title(), escape(' · '.join(checks)) if checks else MISSING,
                         value(json.dumps(actual[revision], ensure_ascii=False)) if revision in actual else MISSING,
                         value(' / '.join(sorted(outcomes.get((revision, 'Recheck'), []))) or None)))
        cards.append(f'<article><h4>{escape(identity)} · {escape(event["revision"].title())}</h4>{review}'
                     f'<p>Оракул <code>{value(oracle)}</code> · {value(event.get("reason"))}</p>'
                     + pre(json.dumps(event['input'], indent=2, ensure_ascii=False))
                     + details('Код оракула', python_source(oracles.get(oracle)))
                     + table(('Ревизия', 'Наблюдаемый статус', 'Возвращённое значение', 'Перепроверка'), rows) + '</article>')
    return ''.join(cards) or '<p>Типизированные записи находок отсутствуют.</p>'


def reviewed_false_positive(item, reviewed):
    event = item['finding']
    return (reviewed and event['case_id'] == REVIEWED_CASE and event.get('oracle') == 'o47'
            and 'REPRODUCED' in item['outcomes'].get(('fixed', 'Recheck'), ()))


def metrics_table(cells):
    def metric(run, name):
        return value(run['metrics'].get(name))

    def count(run, name):
        return value(run['execution_counters'].get(name))

    def reasons(run):
        diagnostics = run.get('execution_diagnostics', {})
        entries = diagnostics.get('unknown', run.get('unknown_reasons', {}))
        def explain(name, reason):
            evidence = diagnostics.get('unknown_evidence', {}).get(name, {}).get(reason)
            if evidence:
                scope = ' / '.join(value(evidence[field]) for field in ('revision', 'phase') if evidence.get(field))
                return f'{escape(reason)} · {scope} · событие {evidence["event_index"]}'
            return f'{escape(reason)} · {MISSING}'
        return '<br>'.join(f'{escape(name)} · {", ".join(explain(name, reason) for reason in entries.get(name, [])) or MISSING}'
                           for name, metric in run['metrics'].items() if metric == 'UNKNOWN') or '—'

    def replay(run):
        reconciled = run.get('execution_diagnostics', {}).get('replay')
        if reconciled is not None:
            return (f'{value(reconciled["completed"])} / {value(reconciled["planned"])} завершено'
                    f'<br>{value(reconciled["incomplete"])} прервано · {value(reconciled["not_attempted"])} без запуска'
                    f'<br>{value(reconciled["omitted"])} вне плана из {value(reconciled["saved"])} находок')
        coverage = run.get('replay_coverage')
        if coverage is None:
            return 'Не применимо' if run['method'] == 'A' else MISSING
        return (f'{value(coverage.get("completed"))} / {value(coverage.get("selected"))} завершено'
                f'<br>{value(coverage.get("omitted"))} пропущено')

    def exploration(run):
        if run['method'] == 'A':
            return 'Не применимо'
        reconciled = run.get('execution_diagnostics', {}).get('exploration')
        if reconciled is not None:
            return (f'{value(reconciled["status"])} · {value(reconciled["reason"])}'
                    f'<br>{value(reconciled["completed_checks"])} проверок · {value(reconciled["observed_calls"])} вызовов'
                    f' · {value(reconciled["observed_findings"])} находок')
        phases = [entry['result'] for entry in run['phases'] if entry.get('phase') == 'explore']
        if not phases:
            return MISSING
        outcomes = '<br>'.join(value(entry.get('status')) for entry in phases)
        coverage = run.get('replay_coverage')
        if coverage is not None:
            outcomes += (f'<br>{value(coverage.get("exploration_checks"))} проверок'
                         f' · {value(coverage.get("exploration_properties"))} свойств с результатом')
        return outcomes

    def finding_count(run):
        return str(sum(run['findings'].values())) if run['findings'] else MISSING

    def rechecks(run):
        reconciled = run.get('execution_diagnostics')
        if reconciled is None:
            return '<br>'.join(f'{escape(status)} × {count}' for status, count in sorted(run['rechecks'].items())) or MISSING
        return '<br>'.join(
            f'{value(row["revision"])} / {value(PHASES.get(row["phase"], row["phase"]))} · '
            f'{row["early"]} ранних, {row["late"]} поздних, {row["REPRODUCED"]} воспроизведено, '
            f'{row["UNSTABLE"]} нестабильно, {row["NOT_RECHECKED"]} без вердикта, '
            f'{row["not_attempted"]} без запуска, {row["unlinked_markers"]} без связи с попыткой'
            for row in reconciled['rechecks']) or MISSING

    fields = [('Провайдер / модель', lambda run: value(run['provider']) + ' / ' + value(run['model'])),
              *((name, lambda run, name=name: metric(run, name)) for name in ('D', 'F', 'F_all')),
              ('Причины неопределённости', reasons),
              ('Завершённые проверки', lambda run: count(run, 'completed_checks')),
              ('Свойства Hypothesis', lambda run: count(run, 'generated_properties')
               if run['method'] == 'C' else 'Не применимо'),
              ('Сохранённые находки', finding_count),
              ('Перепроверка', rechecks),
              ('Повторное исполнение на Fixed', replay), ('Исследование на Fixed', exploration)]
    return table(('Показатель', *(f'{method} / {REQUIREMENTS[req]}' for method, req in CELLS)),
                 [(f'<b>{label}</b>', *('<hr>'.join(cell(run) for run in runs) if runs else MISSING
                                       for runs in cells)) for label, cell in fields])


def defect_sources(runs, fixture):
    contexts = [run['context'] for run in runs]
    first = next((context for context in contexts if context.get('buggy_code')), {})
    buggy = first.get('buggy_code')
    interface = first.get('interface')
    use_fixture = (buggy is not None and fixture and all(
        not context.get('buggy_code') or context['buggy_code'] == fixture.get('buggy') for context in contexts))
    fixed = fixture.get('fixed') if use_fixture else None
    diff = ''.join(unified_diff(buggy.splitlines(keepends=True), fixed.splitlines(keepends=True),
                                fromfile='Buggy', tofile='Fixed')) if fixed is not None else None
    if isinstance(interface, dict):
        interface = f'{interface["module"]}.{interface["name"]}{interface["signature"]}' if all(
            isinstance(interface.get(key), str) for key in ('module', 'name', 'signature')) else None
    description = ADMISSION_DEFECTS.get(runs[0]['defect']) if use_fixture else None
    return buggy, fixed, interface, diff, description


def defect_context(runs, fixture):
    buggy, fixed, interface, diff, description = defect_sources(runs, fixture)
    requirements = []
    for req in ('Full', 'Short'):
        texts = list(dict.fromkeys(run['context']['requirements'] for run in runs
                                   if run['requirements'] == req and 'requirements' in run['context']))
        requirements.append(f'<section><h3>{REQUIREMENTS[req]}</h3>' + ''.join(pre(text) for text in texts or [None])
                            + '</section>')
    return ('<section><h2>Дефект и публичный интерфейс</h2>'
            f'<p><code>{value(interface)}</code></p><div class="two">{"".join(requirements)}</div>'
            '<h3>Buggy → Fixed</h3>' + (f'<p>{escape(description)}</p>' if description else '') + pre(diff)
            + details('Исходники ревизий', '<div class="two"><section><h3>Buggy</h3>' + python_source(buggy)
                      + '</section><section><h3>Fixed</h3>' + python_source(fixed) + '</section></div>')
            + '</section>')


def supported(runs):
    return (bool(runs) and len({run['defect'] for run in runs}) == 1
            and all(run['status'] == 'COMPLETED' and run['protocol_version'] == ACCUMULATED_PROTOCOL
                    and (run['method'], run['requirements']) in CELLS for run in runs))


def prepare_run(run, events, session_id):
    run.update(collect(run, events, session_id == REVIEWED_SESSION))
    run.pop('reproduction')


def render(session_id, runs, fixture=None):
    if not supported(runs):
        raise ValueError('Для сводки нужна завершённая сессия generation-4 по одному дефекту.')
    defect = runs[0]['defect']
    technical = any(run['provider'] == 'Mock' or run['settings'].get('generation_profile') in {'technical', 'pilot'}
                    for run in runs)
    cells = [[run for run in runs if (run['method'], run['requirements']) == cell] for cell in CELLS]
    comparison = metrics_table(cells)
    reviewed = session_id == REVIEWED_SESSION and defect == 'reservations'
    content = []
    for runs_in_cell in cells:
        for run in runs_in_cell:
            run_title = f'{run["method"]} / {REQUIREMENTS[run["requirements"]]} · прогон {run["number"]}'
            content.append(f'<section><h2>{escape(run_title)}</h2><p class="meta">{value(run["id"])}</p>'
                           + ('<p class="review">Доставка первичных событий неполная.</p>'
                              if run.get('observation_delivery_incomplete') else '')
                           + '<h3>Время исполнения</h3>' + timing(run)
                           + execution_evidence(run.get('execution_diagnostics'))
                           + '<h3>Накопление находок</h3>' + timeline_chart(run)
                           + details('Сгенерированный код Python', python_source(run['source']))
                           + details('Контрпримеры · выборка сохранённых случаев', cards(run, reviewed))
                           + '</section>')
    return (f'<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" '
            f'content="width=device-width, initial-scale=1"><title>Сводка эксперимента · {escape(defect)}</title>'
            f'<style>{STYLE}</style><main><header><p class="meta">GENERATION-4 · {escape(session_id)}</p>'
            f'<h1>Сводка эксперимента</h1><p class="defect">{escape(defect)}</p>'
            f'<p>{"Техническая демонстрация. " if technical else ""}Сводка по одному дефекту.</p></header>'
            + defect_context(runs, fixture)
            + '<section><h2>A / C × полные / краткие требования</h2><p>A использует конкретные проверки от LLM. C использует сгенерированные LLM '
              'свойства Hypothesis. Прогоны перечислены в порядке сессии.</p>'
            + f'<div class="matrix">{comparison}</div></section>'
            + ''.join(content) + '</main></html>')


def execution_evidence(diagnostics):
    if diagnostics is None:
        return ''
    calls = table(('Ревизия / этап', 'Вызовы с входом / наблюдавшиеся', 'Уникальные входы', 'Повторные вызовы'), [
        (f'{value(row["revision"])} / {value(PHASES.get(row["phase"], row["phase"]))} / {value(row["operation"])}',
         f'{row["inputs_recorded"]} / {row["observed_calls"]}', str(row['unique_inputs']), str(row['repeat_calls']))
        for row in diagnostics['typed_calls']])
    evidence = table(('Ревизия / этап', 'Причина', 'Свидетельство'), [
        (f'{value(row["revision"])} / {value(row["phase"])}', value(row['reason']),
         f'{value(row["event_index"])} · ' + ', '.join(f'{escape(key)}={value(detail)}'
                                                      for key, detail in row['details'].items()))
        for row in diagnostics['evidence']])
    coverage = ('<p>Счётчики ограничены сохранёнными первичными событиями.</p>' if diagnostics['incomplete'] else '')
    return '<h3>Сверка диагностических счётчиков</h3>' + coverage + calls + evidence


STYLE = """
:root { color-scheme: light; font: 16px/1.5 system-ui, sans-serif; color: #152942; background: #eef3f8 }
body { margin: 0 }
main { width: min(1120px, 95%); margin: 1.5rem auto }
header, main > section { background: white; border: 1px solid #d5e0ec; padding: 1.2rem; margin-bottom: 1rem; border-radius: .75rem }
header { background: #132d47; color: white; padding: 1.6rem }
h1, h2, h3, h4 { line-height: 1.2; margin: .55rem 0 }
h1 { font-size: clamp(2rem, 5vw, 3rem) }
.defect { font-size: 1.25rem }
p, figure { margin: .55rem 0 1rem }
.meta { font: .85rem ui-monospace, monospace; overflow-wrap: anywhere }
.two { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 19rem), 1fr)); gap: 1rem }
.matrix { overflow-x: auto }
.matrix table { min-width: 46rem }
table { width: 100%; border-collapse: collapse; font-size: .9rem }
th { background: #e7eff8; text-align: left }
td, th { border-bottom: 1px solid #d5e0ec; padding: .5rem; vertical-align: top; overflow-wrap: anywhere }
pre { margin: .5rem 0; padding: .85rem; background: #f0f5fb; border-radius: .4rem; overflow: auto; white-space: pre-wrap; overflow-wrap: anywhere }
code, pre { font-family: ui-monospace, Consolas, monospace }
.keyword { color: #521c90; font-weight: bold }
.string { color: #00684f }
.comment { color: #49687e }
.number { color: #9c3d07 }
summary { font-weight: 650; cursor: pointer; padding: .55rem 0 }
article { border-top: 1px solid #d5e0ec; margin: .75rem 0; padding-top: .75rem }
.review { background: #fff1d2; padding: .6rem }
meter { width: min(100%, 9rem); accent-color: #166987 }
svg { display: block; width: min(100%, 530px); height: auto; font-size: 12px }
svg polyline, .axis { fill: none; stroke-width: 2 }
svg .buggy { stroke: #1762a1 }
svg .fixed { stroke: #a04213; stroke-dasharray: 4 2 }
.axis { stroke: #73869a }
@media print {
  @page { margin: 12mm }
  :root, header { color: #152942; background: white }
  main { width: 100%; margin: 0 }
  header, main > section { border: 0; padding: 0 }
  .matrix { overflow: visible }
  .matrix table { min-width: 0; table-layout: fixed }
  h2, h3, h4, summary { break-after: avoid }
  figure, tr { break-inside: avoid }
  details::details-content { content-visibility: visible; display: block; height: auto }
}
"""


def archive_summary(archive, renderer=render):
    with ZipFile(archive) as bundle:
        session = json.loads(bundle.read('session.json'))
        runs = []
        for record in session['runs']:
            events = json.loads(bundle.read(f'runs/{record["id"]}/events.json'))
            run = build_report([{**record, 'events': events}], include_events=False)['runs'][0]
            prepare_run(run, events, session['id'])
            runs.append(run)
        fixture = None
        if supported(runs):
            member = f'inputs/{runs[0]["defect"]}.json'
            if member in bundle.namelist():
                fixture = json.loads(bundle.read(member))
        return renderer(session['id'], runs, fixture)


def archive_html(archive):
    return archive_summary(archive)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    html = archive_html(args.archive)
    with args.output.open('x', encoding='utf-8') as output:
        output.write(html)


if __name__ == '__main__':
    main()
