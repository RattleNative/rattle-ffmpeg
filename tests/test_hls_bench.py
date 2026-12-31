import os
from pathlib import Path
import tempfile
import unittest

from hls_bench import measure


class MeasureTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.binary = self.root / 'packager'
        self.dest = self.root / 'out'

    def script(self, body):
        self.binary.write_text(f'#!/bin/sh\necho $$ > "{self.root}/pid"\n' + body)
        self.binary.chmod(0o700)

    def test_timeout_reaps_child_in_each_phase(self):
        for phase in ('publication', 'completion'):
            with self.subTest(phase=phase):
                publish = f'mkdir "{self.dest}" && touch "{self.dest}/index.m3u8"\n'
                self.script((publish if phase == 'completion' else '') + 'exec sleep 30\n')
                with self.assertRaisesRegex(TimeoutError, phase):
                    measure(self.binary, 'input', self.dest, '2', 0.2, 0.1)
                pid = int((self.root / 'pid').read_text())
                with self.assertRaises(ChildProcessError):
                    os.waitpid(pid, os.WNOHANG)

    def test_completed_child_keeps_resource_measurements(self):
        self.script(f'mkdir "{self.dest}" && echo "#EXT-X-ENDLIST" > "{self.dest}/index.m3u8"\n')
        first, elapsed, cpu, rss = measure(self.binary, 'input', self.dest, '2', 2, 2)
        self.assertLessEqual(first, elapsed)
        self.assertGreaterEqual(cpu, 0)
        self.assertGreater(rss, 0)


if __name__ == '__main__':
    unittest.main()
