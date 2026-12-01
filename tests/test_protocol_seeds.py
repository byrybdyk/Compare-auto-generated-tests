import unittest

from app.run_queue import plan_runs
from app.seed_plan import materialize


class SeedPlanTests(unittest.TestCase):
    def test_seed_pairing_is_reproducible_across_order_and_distinct_across_repeats(self):
        source = plan_runs(['Full', 'Short'], 4, 120, ['A', 'C'])['runs']
        sequential = materialize(source, 'fixture', 765, 'sequential')
        randomized = materialize(source, 'fixture', 765, 'randomized')
        self.assertEqual(randomized, materialize(source, 'fixture', 765, 'randomized'))
        self.assertNotEqual(sequential, randomized)
        indexed = lambda rows: {row['planned_position']: row['seeds'] for row in rows}
        self.assertEqual(indexed(sequential), indexed(randomized))
        for repeat in range(1, 5):
            block = [row['seeds'] for row in randomized if row['repeat'] == repeat]
            self.assertEqual(len({entry['llm'] for entry in block}), 1)
            self.assertEqual(len({entry['hypothesis_search'] for entry in block}), 1)
            self.assertNotEqual(block[0]['llm'], block[0]['hypothesis_search'])
        self.assertEqual(len({row['seeds']['llm'] for row in sequential}), 4)
