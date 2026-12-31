"""Manage a local EVENT packager during the browser preview benchmark."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import subprocess
import time


def published(folder):
    try:
        return (folder / 'index.m3u8').is_file() and (folder / 's0.m4s').stat().st_size > 0
    except FileNotFoundError:
        return False


def stop(process, timeout):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=timeout)


def wait_for_completion(process, deadline, stop_timeout):
    try:
        status = process.wait(timeout=max(0, deadline - time.monotonic()))
    except subprocess.TimeoutExpired:
        stop(process, stop_timeout)
        raise
    if status:
        raise subprocess.CalledProcessError(status, process.args)


@contextmanager
def event_process(args, folder, interval, ready_timeout=60, finish_timeout=300, stop_timeout=2):
    with ThreadPoolExecutor(max_workers=1) as worker:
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
            # Enforce the deadline even while the caller blocks in the browser.
            published_at = time.monotonic()
            deadline = published_at + finish_timeout
            finished = worker.submit(wait_for_completion, process, deadline, stop_timeout)
            yield published_at
            finished.result()
        finally:
            # On playback failure release the waiter before joining its thread.
            stop(process, stop_timeout)
