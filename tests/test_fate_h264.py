"""Offline negative controls for the FATE comparison harness."""
from pathlib import Path
from subprocess import CompletedProcess
import tempfile
import unittest
from unittest.mock import patch
import zlib

import fate_h264 as fate


class ComparisonTest(unittest.TestCase):
    def compare(self, output, code=0, oracle=b'abcdef'):
        with tempfile.TemporaryDirectory() as location:
            root = Path(location)
            checksum = zlib.adler32(b'abcdef', 0)
            (root / 'sample.264.crc').write_text(f'0, 0, 0, 1, 6, {checksum:#x}\n')
            with patch.object(fate, 'CACHE', root), \
                 patch.object(fate.subprocess, 'run', side_effect=[
                     CompletedProcess([], 0), CompletedProcess([], code, output)]), \
                 patch.object(fate.subprocess, 'check_output', return_value=oracle):
                return fate.compare('sample.264', root)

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
