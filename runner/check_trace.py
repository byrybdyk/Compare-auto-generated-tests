class CheckTrace:
    """Accumulate evaluator observations independently from the process outcome."""

    def __init__(self, generated_cases):
        self.counts = dict(generated_cases=generated_cases, examples=0, precondition_skips=0,
                           started_checks=0, completed_checks=0, passes=0, failures=0,
                           technical_errors=0, unfinished_checks=0)
        self.results = []
        self.faults = []
        self.returned = 0

    def observe(self, event, searching):
        kind = event['type']
        if kind == 'example':
            self.counts['examples'] += 1
        elif kind == 'started':
            self.counts['started_checks'] += 1
        elif kind in {'fault', 'result'}:
            status = event['status']
            self.returned += bool(event.get('check_started'))
            if status in {'PASS', 'FAIL'}:
                self.counts['completed_checks'] += 1
                self.counts['passes' if status == 'PASS' else 'failures'] += 1
            elif status == 'PRECONDITION_SKIPPED':
                self.counts['precondition_skips'] += 1
            else:
                self.counts['technical_errors'] += 1
                self.faults.append(status)
            if not searching or (status not in {'PASS', 'FAIL', 'PRECONDITION_SKIPPED'}):
                self.results.append(event)

    def summarize(self, status, reason, candidates):
        self.counts['unfinished_checks'] = max(0, self.counts['started_checks'] - self.returned)
        self.counts['counterexamples'] = len(candidates)
        if status == 'PASS':
            if self.faults:
                priority = ('INFRASTRUCTURE_ERROR', 'TARGET_INTERFACE_MISSING', 'EXECUTION_EXCEPTION',
                            'ARTIFACT_CONTRACT', 'ARGUMENT_INCOMPATIBLE')
                status = next((error for error in priority if error in self.faults), self.faults[0])
            elif self.counts['failures']:
                status = 'FAIL'
            elif not self.counts['completed_checks']:
                status = 'NO_CHECKS'
            reason = status if status not in {'PASS', 'FAIL'} else 'COMPLETED'
        elif status == 'INFRASTRUCTURE_ERROR':
            self.counts['technical_errors'] += 1
        return {'status': status, 'stop_reason': reason, 'completed_checks': self.counts['completed_checks'],
                'counters': self.counts, 'case_results': self.results, 'candidates': candidates,
                'complete': status in {'PASS', 'FAIL'} and not self.counts['unfinished_checks']}
