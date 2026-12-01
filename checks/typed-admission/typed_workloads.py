from labels import choose_label
from measurements import window_total


WORKLOADS = [
    (window_total,
     'Return the sum of readings from the start index inclusive to the stop index exclusive, multiplied by factor. '
     'Indices beyond the available readings clip to the end. An empty window has total zero. '
     'readings must be a list of integers, window must be a two-element tuple of integers with '
     '0 <= start <= stop, and factor must be an integer. Boolean values are not integers for this interface. '
     'Reject invalid arguments with ValueError.', ''),
    (choose_label,
     'Return the label of the entry with the largest weight. When several entries share that weight, '
     'return the label of the first one in input order. For an empty list, return fallback. '
     'entries must be a list of two-element tuples holding a string label and an integer weight. '
     'A boolean is not a valid weight. fallback must be a string or None. '
     'Validate every entry and raise ValueError for invalid arguments.', ''),
]
