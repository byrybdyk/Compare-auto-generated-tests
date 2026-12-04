import unittest

from scale import scale


class Regression(unittest.TestCase):
    def test_signed_multiplier(self):
        self.assertEqual(scale(7, -2), -14)


if __name__ == "__main__":
    unittest.main()
