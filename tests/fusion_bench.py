"""Compare one fused command with two Rattle commands connected by a pipe."""
import argparse
import filecmp
from pathlib import Path
import random
from statistics import median
import subprocess
import tempfile
from time import perf_counter_ns

from raw import TOOL, arguments


def run(src, target, fused, width, height):
    if fused:
        subprocess.run([TOOL, *arguments(width, height, src, '-', 'half-nv12')],
                       stdout=target, check=True)
        return
    scale = [TOOL, *arguments(width, height, src, '-', 'yuv420p')]
    pack = [TOOL, *arguments(width // 2, height // 2)]
    with subprocess.Popen(scale, stdout=subprocess.PIPE) as producer:
        try:
            subprocess.run(pack, stdin=producer.stdout, stdout=target, check=True)
        finally:
            producer.stdout.close()
        status = producer.wait()
        if status:
            raise subprocess.CalledProcessError(status, scale)


def benchmark(folder, frames, rounds):
    w, h = 3840, 2160
    src = folder / 'in.yuv'
    rng = random.Random(42)
    with src.open('wb') as f:
        for _ in range(frames):
            f.write(rng.randbytes(w * h * 3 // 2))
    outputs = [folder / 'pipe.nv12', folder / 'fused.nv12']
    for fused, dest in enumerate(outputs):
        with dest.open('wb') as f:
            run(src, f, fused, w, h)
    if outputs[0].stat().st_size != frames * w * h * 3 // 8 or not filecmp.cmp(*outputs, shallow=False):
        raise ValueError('Output mismatch')
    times = [[], []]
    for step in range(rounds + 2):
        for fused in (step % 2, 1 - step % 2):
            start = perf_counter_ns()
            run(src, subprocess.DEVNULL, fused, w, h)
            elapsed = (perf_counter_ns() - start) / 1e6
            if step >= 2:
                times[fused].append(elapsed)
    pipe, fused = map(median, times)
    print(f'{frames} 4K frames, {rounds} runs per path, warm file to /dev/null')
    print(f'Two processes: {pipe:.3f} ms, fused: {fused:.3f} ms, ratio: {pipe/fused:.2f}x')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--frames', type=int, default=12)
    parser.add_argument('--rounds', type=int, default=10)
    args = parser.parse_args()
    if min(args.frames, args.rounds) < 1:
        parser.error('Use positive frame and round counts')
    with tempfile.TemporaryDirectory() as folder:
        benchmark(Path(folder), args.frames, args.rounds)
