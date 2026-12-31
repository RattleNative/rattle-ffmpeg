"""Manage a local EVENT packager during the browser preview benchmark."""
from contextlib import contextmanager
import subprocess
import time


def published(folder):
    try:
        return (folder / 'index.m3u8').is_file() and (folder / 's0.m4s').stat().st_size > 0
    except FileNotFoundError:
        return False


@contextmanager
def event_process(args, folder, interval, ready_timeout=60, finish_timeout=300, stop_timeout=2):
    process = subprocess.Popen(args)
    try:
        deadline = time.monotonic() + ready_timeout
        while not published(folder):
            if process.poll() is not None:
                # Publication and exit can race the first filesystem check.
                if not published(folder):
                    raise RuntimeError(f'EVENT exited before publication ({process.returncode})')
                break
            if time.monotonic() >= deadline:
                raise subprocess.TimeoutExpired(args, ready_timeout)
            time.sleep(interval)
        # Playback runs concurrently with packaging. Its time counts
        # against the completion budget even when the player is slow.
        deadline = time.monotonic() + finish_timeout
        yield
        status = process.wait(timeout=max(0, deadline - time.monotonic()))
        if status:
            raise subprocess.CalledProcessError(status, args)
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=stop_timeout)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=stop_timeout)
