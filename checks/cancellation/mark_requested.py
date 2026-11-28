"""Commit-only cancellation fault injection for the crash-boundary test."""
import json
import sys
from pathlib import Path
from uuid import UUID
from app import run_queue

identifier = sys.argv[1]
assert UUID(identifier).hex == identifier
print(json.dumps({'pending': run_queue.request_cancel(Path('/data/runs.sqlite'), identifier)}))
