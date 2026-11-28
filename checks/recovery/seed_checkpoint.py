"""Inject a durable crash boundary, without executing generated code."""
import json
import sqlite3
import sys
from uuid import uuid4

identifier = uuid4().hex
settings = {'provider': 'Mock', 'defect': 'score-fixture', 'scenario': 'success',
            'budget': 120, 'repeats': 1, 'requirements': ['Full'], 'methods': ['A']}
events = [{'stage': 'queued', 'provider': 'Mock', 'settings': settings},
          {'stage': 'generation_session', 'session_id': uuid4().hex},
          {'stage': 'buggy', 'budget': 100, 'code': 'assert score(2) == 3'}]
if len(sys.argv) > 1 and sys.argv[1] == 'completed':
    events.append({'stage': 'completed', 'metrics': {'D': 0, 'F': 0}})
with sqlite3.connect('/data/runs.sqlite') as db:
    db.execute('BEGIN IMMEDIATE')
    db.execute("INSERT INTO jobs(session_id,run_id,number,settings,status,attempts) VALUES (?,?,?,?,?,?)",
               (identifier, identifier, 1, json.dumps(settings), 'RUNNING', 1))
    db.executemany('INSERT INTO events(run_id,payload) VALUES (?,?)',
                   [(identifier, json.dumps(event)) for event in events])
print(identifier)
