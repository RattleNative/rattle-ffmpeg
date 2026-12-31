"""Compare two native HLS builds on Linux, checking every output byte first."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
from statistics import median
import tempfile
import time

from hls import command, TOOL


def measure(binary, source, dest, interval):
    args = [str(binary), *map(str, command(source, dest, interval)[1:])]
    playlist = dest / 'index.m3u8'
    start = time.perf_counter_ns()
    pid = os.posix_spawn(args[0], args, os.environ)
    first = None
    while True:
        if first is None and playlist.exists():
            first = time.perf_counter_ns()
        done, status, usage = os.wait4(pid, os.WNOHANG if first is None else 0)
        if done:
            break
        time.sleep(0.0002)
    end = time.perf_counter_ns()
    if status or not playlist.read_bytes().endswith(b'#EXT-X-ENDLIST\n'):
        raise RuntimeError(f'{binary} did not complete HLS output')
    return ((first or end) - start) / 1e6, (end - start) / 1e6, (
        usage.ru_utime + usage.ru_stime) * 1000, usage.ru_maxrss / 1024


def hashes(folder):
    result = {}
    for path in folder.iterdir():
        with path.open('rb') as stream:
            result[path.name] = hashlib.file_digest(stream, 'sha256').digest()
    return result


def benchmark(args, folder):
    dest = folder / 'out'
    builds = [args.reference, TOOL]
    samples = [[], []]
    for step in range(args.rounds + 1):
        for i in (0, 1) if step % 2 == 0 else (1, 0):
            values = measure(builds[i], args.input, dest, args.interval)
            if step:
                samples[i].append(values)
            elif i == 0:
                expected = hashes(dest)
            elif hashes(dest) != expected:
                raise ValueError('Playlist, init or fragment bytes changed')
            shutil.rmtree(dest)
    print(f'{args.rounds} timed runs per build, {len(expected)} identical files')
    print('binary,first_ms,wall_ms,cpu_ms,peak_rss_mib')
    for build, runs in zip(builds, samples):
        print(build, *(f'{median(series):.3f}' for series in zip(*runs)), sep=',')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path)
    parser.add_argument('--reference', type=Path, required=True)
    parser.add_argument('--interval', default='2')
    parser.add_argument('--rounds', type=int, default=7)
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error('Use at least one timed round')
    with tempfile.TemporaryDirectory() as tmp:
        benchmark(args, Path(tmp))
