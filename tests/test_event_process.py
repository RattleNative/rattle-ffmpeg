import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from event_process import event_process


class EventTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def publish(self):
        (self.folder / 'index.m3u8').write_text('#EXTM3U')
        (self.folder / 's0.m4s').write_bytes(b'segment')

    def stalled(self):
        args = [sys.executable, '-c', 'import time; time.sleep(30)']
        self.child = subprocess.Popen(args)
        self.addCleanup(self.child.wait)
        self.addCleanup(self.child.kill)
        launch = patch('event_process.subprocess.Popen', return_value=self.child)
        launch.start()
        self.addCleanup(launch.stop)
        return event_process(args, self.folder, 0.001, 0.05, 0.05)

    def test_timeout_before_publication(self):
        with self.assertRaises(subprocess.TimeoutExpired), self.stalled():
            self.fail('unexpected publication')
        self.assertIsNotNone(self.child.returncode)

    def test_timeout_after_publication(self):
        self.publish()
        with self.assertRaises(subprocess.TimeoutExpired), self.stalled():
            pass
        self.assertIsNotNone(self.child.returncode)

    def test_playback_failure_reaps_packager(self):
        self.publish()
        with self.assertRaisesRegex(RuntimeError, 'playback'), self.stalled():
            raise RuntimeError('playback')
        self.assertIsNotNone(self.child.returncode)

    def test_worker_ignoring_termination_is_killed_and_reaped(self):
        args = [sys.executable, '-c', """
import os, signal, sys, time
from pathlib import Path
signal.signal(signal.SIGTERM, signal.SIG_IGN)
folder = Path(sys.argv[1])
(folder / 's0.m4s').write_bytes(b'fragment')
(folder / 'pid').write_text(str(os.getpid()))
(folder / 'index.m3u8').touch()
time.sleep(30)
""", str(self.folder)]
        with self.assertRaises(subprocess.TimeoutExpired):
            with event_process(args, self.folder, 0.001, 2, 0.05, 0.2):
                pid = int((self.folder / 'pid').read_text())
        with self.assertRaises(ChildProcessError):
            os.waitpid(pid, os.WNOHANG)

    def test_exit_without_segment(self):
        (self.folder / 'index.m3u8').touch()
        with self.assertRaisesRegex(RuntimeError, 'before publication'):
            with event_process([sys.executable, '-c', 'pass'], self.folder, 0.001, 2):
                self.fail('unexpected publication')


if __name__ == '__main__':
    unittest.main()
