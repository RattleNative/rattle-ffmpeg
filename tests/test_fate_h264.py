"""Offline negative controls for the FATE comparison harness."""
from pathlib import Path
from subprocess import CompletedProcess
import tempfile
import unittest
from unittest.mock import patch
import zlib

import fate_h264 as fate


class ComparisonTest(unittest.TestCase):
    def compare(self, output, code=0, oracle=b'abcdef', name='sample.264', frames=(b'abcdef',)):
        with tempfile.TemporaryDirectory() as location:
            root = Path(location)
            rows = [f'0, {i}, {i}, 1, {len(frame)}, {zlib.adler32(frame, 0):#x}\n'
                    for i, frame in enumerate(frames)]
            (root / (name+'.crc')).write_text(''.join(rows))
            with patch.object(fate, 'CACHE', root), \
                 patch.object(fate.subprocess, 'run', side_effect=[
                     CompletedProcess([], 0), CompletedProcess([], code, output)]), \
                 patch.object(fate.subprocess, 'check_output', return_value=oracle):
                return fate.compare(name, root)

    def test_reordered_reference_prefix_never_passes(self):
        frames = [bytes([i])*6 for i in range(7)]
        prefix = frames[0] + frames[3] + frames[6]

        def check(data, code):
            return self.compare(data, code, b''.join(frames), 'CABACI3_Sony_B.jsv', frames)

        rejected = check(prefix, 1)
        self.assertEqual(rejected['status'], 'rejected')
        self.assertEqual(rejected['display_indices'], [0, 3, 6])
        self.assertEqual(check(prefix, 0)['status'], 'mismatch')
        self.assertEqual(check(prefix[:-1]+b'x', 1)['status'], 'mismatch')

    def test_one_byte_difference(self):
        result = self.compare(b'abcDef')
        self.assertEqual(result['status'], 'mismatch')
        self.assertEqual(result['first_byte'], 3)

    def test_wrong_length(self):
        for output in [b'', b'abcde', b'abcdefg']:
            self.assertEqual(self.compare(output)['status'], 'mismatch')

    def test_local_agreement_cannot_override_upstream(self):
        self.assertEqual(self.compare(b'abcDef', oracle=b'abcDef')['status'], 'oracle-mismatch')

    def test_exit_status_matters(self):
        self.assertEqual(self.compare(b'abcdef')['status'], 'pass')
        self.assertEqual(self.compare(b'abcdef', 1)['status'], 'rejected')
        self.assertEqual(self.compare(b'abcdef', -1)['status'], 'error')


if __name__ == '__main__':
    unittest.main()
