import tempfile
import unittest
from hashlib import sha256
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException
from pydantic import create_model

from app.accumulated_fixture import artifact
from app.technical_execution import EARLY_RECHECK_V1
from runner import service
from runner.observation_journal import ObservationJournal


class EarlyRecheckRunnerTests(unittest.IsolatedAsyncioTestCase):
    def job(self):
        code = artifact('C')
        return service.ObservedJob(
            run_id='0' * 32, defect='synthetic-typed', revision='buggy',
            environment='python-3.7', artifact_sha256=sha256(code.encode()).hexdigest(),
            code=code, budget=30, phase='search', protocol='generation-4',
            observation_deadline=900,
        )

    async def test_old_journal_hash_allows_retry(self):
        job = self.job()
        legacy = create_model('LegacyObservedJob', __base__=service.TestJob,
                              observation_deadline=(float, ...))
        request = legacy(**job.model_dump(exclude={'execution_order', 'recheck_per_property'}))
        request_hash = sha256(request.model_dump_json().encode()).hexdigest()
        phase = '1' * 32
        with tempfile.TemporaryDirectory() as work:
            journal = ObservationJournal(Path(work) / 'runner.sqlite')
            journal.start(phase, job.run_id, request_hash)
            with patch.object(service.app.state, 'journal', journal, create=True):
                self.assertEqual(await service.start_observed_phase(phase, job), {'phase_id': phase})
                with self.assertRaises(HTTPException) as raised:
                    await service.start_observed_phase(
                        phase, job.model_copy(update={'execution_order': EARLY_RECHECK_V1}))
                self.assertEqual(raised.exception.status_code, 409)

    async def test_late_setup_keeps_parent_cutoff_and_launch_failure_is_unconfirmed(self):
        job = self.job().model_copy(update={
            'phase': 'recheck',
            'selection': {'id': 'empty', 'input': {'args': [[0], {'$tuple': [0, 0]}], 'kwargs': {}}},
        })
        create = AsyncMock(side_effect=OSError('Docker unavailable'))
        with patch.object(service, 'monotonic', return_value=19), \
                patch.object(service, 'time', return_value=119), \
                patch.object(service.asyncio, 'create_subprocess_exec', create):
            result = await service.execute_early_recheck(job, (20, 120))
        args = create.await_args.args
        self.assertEqual(args[args.index(service.WATCHDOG) + 1], '120')
        self.assertEqual(result['status'], 'INFRASTRUCTURE_ERROR')
        self.assertEqual(result['completed_checks'], 0)

    async def test_container_create_503_is_unconfirmed(self):
        with patch.object(service, 'execute', AsyncMock(side_effect=HTTPException(503))):
            result = await service.execute_early_recheck(self.job(), (20, 120))
        self.assertEqual(result['stop_reason'], 'RECHECK_LAUNCH_FAILED')
