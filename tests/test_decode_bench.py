import csv
import tempfile
import unittest
from pathlib import Path

from decode_bench import report


class ThroughputTests(unittest.TestCase):
    def test_only_native_runs_must_exceed_floor(self):
        report({'ffmpeg-1': [(2, 2)], 'rffmpeg': [(0.9, 5), (0.99, 4)]}, 921, 921)

    def test_slow_outlier_and_equality_fail_even_with_fast_median(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'results.csv'
            samples = [(0.5, 4), (1.0, 6), (0.3, 4), (1.1, 5), (0.6, 3)]
            with self.assertRaisesRegex(SystemExit, r'rounds \[2, 4\]'):
                report({'rffmpeg': samples}, 921, 921, path)
            with path.open() as file:
                rows = list(csv.DictReader(file))
            self.assertEqual(len(rows), 5)
            self.assertEqual(float(rows[1]['fps']), 921)

    def test_threshold_uses_unrounded_rate(self):
        report({'rffmpeg': [(0.9999999, 3)]}, 921, 921)


if __name__ == '__main__':
    unittest.main()
