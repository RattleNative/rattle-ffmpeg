import csv
import tempfile
import unittest
from pathlib import Path

from decode_bench import benchmark, frame_count, report
from unittest.mock import patch


class ThroughputTests(unittest.TestCase):
    def test_field_samples_count_as_one_decoded_picture(self):
        metadata = b'{"streams":[{"codec_name":"h264","width":16,"height":32,"nb_frames":"2"}]}'
        with patch('decode_bench.subprocess.check_output', return_value=metadata), \
                patch('decode_bench.digest', return_value=('same', 16*32*3//2)), \
                patch('decode_bench.subprocess.run'), \
                patch('decode_bench.time.perf_counter', side_effect=[0, 1]*3):
            with self.assertRaisesRegex(SystemExit, 'did not exceed'):
                benchmark('fields.mp4', 1, None, minimum=1.5)

    def test_incomplete_output(self):
        for size in (0, 383, 385):
            with self.assertRaises(ValueError):
                frame_count(size, 16, 16)
        self.assertEqual(frame_count(384*2, 16, 16), 2)
        self.assertEqual(frame_count(17, 3, 3), 1)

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
