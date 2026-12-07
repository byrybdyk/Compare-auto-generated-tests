"""Verify compact diagnostics against the seeded archive and a partial journal."""

import json
import sqlite3
from urllib.error import HTTPError
from urllib.request import urlopen

from app.web import DATABASE


def fetch(path):
    with urlopen('http://127.0.0.1:8000' + path, timeout=60) as response:
        body = response.read()
    return json.loads(body), len(body)


with sqlite3.connect(DATABASE) as db:
    db.execute("UPDATE jobs SET status='CANCELLED_DURING_EXECUTION' WHERE run_id='synthetic'")
    extra = [
        {'stage': 'phase_started', 'revision': 'buggy', 'phase': 'search', 'budget': 41,
         'delivery_id': 'partial-delivery'},
        {'stage': 'property_progress', 'revision': 'buggy', 'phase': 'search',
         'property': {'id': 'property', 'examples': 100000, 'unique_inputs': 100000,
                      'started': 100000, 'PASS': 100000}},
        {'stage': 'counterexample', 'case_id': 'property', 'input': {'args': [123], 'kwargs': {}}},
        {'stage': 'outcome_checkpoint', 'classification_version': 'execution-4',
         'outcomes': {'D': 'UNKNOWN', 'F': 'UNKNOWN'}},
    ]
    db.executemany("INSERT INTO events(run_id,payload) VALUES ('synthetic',?)",
                   ((json.dumps(event),) for event in extra))

for session in ('archived', 'synthetic'):
    path = f'/api/sessions/{session}/report'
    full, full_size = fetch(path)
    compact, compact_size = fetch(path + '?compact=true')
    for key in ('summary', 'descriptive_groups', 'scientific_groups', 'intermediate'):
        assert compact[key] == full[key], key
    for original, row in zip(full['runs'], compact['runs'], strict=True):
        assert 'events' not in row
        assert row['metrics'] == original['metrics']
        assert row['execution_counters'] == original['execution_counters']
        assert row['observation_delivery_incomplete'] == original['observation_delivery_incomplete']
        run = f"/api/runs/{row['id']}"
        monitor, monitor_size = fetch(run + '/monitor?compact=true')
        page, page_size = fetch(run + '/events?preview=true')
        assert len(page['entries']) == 100
        assert all('event' not in entry for entry in page['entries'])
        older, _ = fetch(run + f"/events?preview=true&before={page['before']}")
        assert page['entries'][-1]['id'] > older['entries'][0]['id']
        latest, _ = fetch(run + f"/events/{page['entries'][0]['id']}")
        assert latest == original['events'][-1]
        preview, _ = fetch(run + f"/events/{page['entries'][0]['id']}?preview=true")
        assert len(preview['text']) <= 131072
        if preview['truncated']:
            assert session == 'archived' and len(preview['text']) == 131072
        else:
            assert json.loads(preview['text']) == latest
        findings, _ = fetch(run + '/events?preview=true&kind=findings')
        assert findings['entries'] and all(entry['stage'] in {'counterexample', 'exploration_finding', 'recheck',
                                                              'transfer_incompatible', 'finding'} for entry in findings['entries'])
        try:
            fetch(f"/api/runs/missing/events/{page['entries'][0]['id']}")
        except HTTPError as error:
            assert error.code == 404
        else:
            raise AssertionError('Event lookup must be scoped to its run')
        assert compact_size < full_size / 10
        assert monitor_size < full_size / 10
        assert page_size < 20000
        print(json.dumps({'session': session, 'run': row['id'], 'events': len(original['events']),
                          'full_bytes': full_size, 'compact_bytes': compact_size,
                          'monitor_bytes': monitor_size, 'page_bytes': page_size}))
