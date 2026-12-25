import json


class CheckTrace:
    """Accumulate evaluator observations independently from the process outcome."""

    def __init__(self, generated_cases, *, accumulated=False):
        self.counts = dict(generated_cases=generated_cases, examples=0, precondition_skips=0,
                           started_checks=0, completed_checks=0, passes=0, failures=0,
                           technical_errors=0, unfinished_checks=0)
        self.results = []
        self.faults = []
        self.returned = 0
        self.properties = {}
        self.repeat_findings = 0
        self.accumulated = accumulated
        self.inputs = set()

    def observe(self, event, searching):
        kind = event['type']
        counters = self.properties.get(event.get('id'))
        if counters is not None:
            if kind in {'property_started', 'property_progress', 'property_finished'}:
                counters.update({key: value for key, value in event.items() if key not in {'type', 'id'}})
            elif kind in {'example', 'started', 'result'}:
                metric = event['status'] if kind == 'result' else kind
                counters[metric] = counters.get(metric, 0) + 1
        if kind == 'example':
            self.counts['examples'] += 1
        elif kind == 'started':
            self.counts['started_checks'] += 1
        elif kind in {'fault', 'result'}:
            status = event['status']
            if self.accumulated and not searching and 'input' in event:
                self.inputs.add(json.dumps(event['input'], separators=(',', ':'), allow_nan=False))
                self.counts['input_observations'] = self.counts.get('input_observations', 0) + 1
            if self.accumulated and status not in {'PASS', 'FAIL', 'PRECONDITION_SKIPPED'}:
                field = status.lower()
                self.counts[field] = self.counts.get(field, 0) + 1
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
        diagnostics = {}
        if self.accumulated and self.counts['generated_cases']:
            self.counts.update(unique_inputs=len(self.inputs),
                               repeat_inputs=self.counts.get('input_observations', 0) - len(self.inputs),
                               valid_cases=self.counts['generated_cases'])
        if self.properties:
            self.counts.update(generated_properties=len(self.properties),
                               started_properties=sum('seed' in item for item in self.properties.values()),
                               finished_properties=sum('reason' in item for item in self.properties.values()),
                               repeat_findings=self.repeat_findings)
            diagnostics = {'properties': {key: {'reason': reason if 'seed' in row else 'NOT_STARTED', **row}
                                          for key, row in self.properties.items()},
                           'repeat_findings': self.repeat_findings}
        return {'status': status, 'stop_reason': reason, 'completed_checks': self.counts['completed_checks'],
                'counters': self.counts, 'case_results': self.results, 'candidates': candidates,
                'complete': status in {'PASS', 'FAIL'} and not self.counts['unfinished_checks'], **diagnostics}
