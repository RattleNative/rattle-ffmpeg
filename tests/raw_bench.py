"""Measure complete raw video pipelines after byte-for-byte validation."""
import argparse
import filecmp
from pathlib import Path
import random
from statistics import median
import subprocess
import tempfile
from time import perf_counter_ns

from raw import arguments, TOOL


MODES = ['nv12', 'yuv420p', 'half-nv12', 'yuv444p']


def benchmark(folder, mode, args):
    w, h = args.width, args.height
    size = w * h * 3
    if mode != 'yuv444p':
        size //= 2
    src = folder / 'input.raw'
    rng = random.Random(42)
    with src.open('wb') as f:
        for _ in range(args.frames):
            f.write(rng.randbytes(size))
    programs = [[TOOL, '-filter_threads', str(n)] for n in args.threads]
    programs.append(['ffmpeg', '-v', 'error'])
    if args.scalar and mode != 'half-nv12':
        programs.append([args.scalar])
    expected = folder / 'expected.raw'
    measured = folder / 'measured.raw'
    for i, program in enumerate(programs):
        output = measured if i else expected
        subprocess.run([*program, *arguments(w, h, src, output, mode)], check=True)
        if i:
            if not filecmp.cmp(expected, measured, shallow=False):
                raise ValueError(f'{mode} mismatch: {program}')
            measured.unlink()
    expected.unlink()
    times = [[] for _ in programs]
    for step in range(args.rounds + 2):
        for j in range(len(programs)):
            i = (step + j) % len(programs)
            cmd = [*programs[i], *arguments(w, h, src, '-', mode)]
            start = perf_counter_ns()
            subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)
            elapsed = (perf_counter_ns() - start) / 1e6
            if step >= 2:
                times[i].append(elapsed)
    print(f'{mode}: {w}x{h}, {args.frames} frames, {args.rounds} runs, warm file to /dev/null')
    for program, series in zip(programs, times):
        print(f'  {" ".join(map(str, program))}: {median(series):.3f} ms')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--threads', type=int, nargs='+', default=[1],
                        help='Rattle filter thread counts to compare')
    parser.add_argument('--modes', choices=MODES, nargs='+', default=MODES)
    parser.add_argument('--scalar', type=Path, help='Path to a scalar rffmpeg build')
    parser.add_argument('--rounds', type=int, default=9)
    parser.add_argument('--frames', type=int, default=24)
    parser.add_argument('--width', type=int, default=1920)
    parser.add_argument('--height', type=int, default=1080)
    args = parser.parse_args()
    if min(args.threads) < 1 or max(args.threads) > 32:
        parser.error('Thread counts must be between 1 and 32')
    if min(args.width, args.height, args.rounds, args.frames) < 1 or args.width % 4 or args.height % 4:
        parser.error('Use positive counts and dimensions divisible by four')
    with tempfile.TemporaryDirectory() as folder:
        for mode in args.modes:
            benchmark(Path(folder), mode, args)
