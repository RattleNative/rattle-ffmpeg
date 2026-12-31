"""Check decoded YUV output before timing single-thread and automatic H.264 decoding."""
import argparse
import csv
import math
import hashlib
import json
import resource
from statistics import median
import subprocess
import time
from pathlib import Path

from avc_decode import command


def digest(args):
    with subprocess.Popen(args, stdout=subprocess.PIPE) as proc:
        sha = hashlib.sha256()
        size = 0
        while chunk := proc.stdout.read(1024 * 1024):
            sha.update(chunk)
            size += len(chunk)
        if proc.wait():
            raise subprocess.CalledProcessError(proc.returncode, args)
    return sha.hexdigest(), size


def frame_count(size, width, height):
    # One MP4 sample may contain a field. Count complete output pictures.
    if width <= 0 or height <= 0:
        raise ValueError('Invalid frame dimensions')
    frame_size = width*height + 2*((width+1)//2)*((height+1)//2)
    frames, remainder = divmod(size, frame_size)
    if frames < 1 or remainder:
        raise ValueError('Expected whole nonempty YUV420p frames')
    return frames


def cpu():
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return usage.ru_utime + usage.ru_stime


def report(results, frames, minimum=None, output=None):
    print('program,median_ms,cpu_ms,fps,slowest_fps')
    for name, series in results.items():
        wall, work = map(median, zip(*series))
        slowest = frames / max(elapsed for elapsed, _ in series)
        print(f'{name},{1000*wall:.2f},{1000*work:.2f},{frames/wall:.2f},{slowest:.2f}')
    if output:
        with output.open('w', newline='') as file:
            writer = csv.writer(file, lineterminator='\n')
            writer.writerow(['round', 'program', 'wall_s', 'cpu_s', 'fps'])
            for name, series in results.items():
                for i, (elapsed, work) in enumerate(series, 1):
                    writer.writerow([i, name, elapsed, work, frames/elapsed])
    if minimum is not None:
        misses = [i for i, (elapsed, _) in enumerate(results['rffmpeg'], 1)
                  if frames/elapsed <= minimum]
        if misses:
            raise SystemExit(f'rffmpeg did not exceed {minimum:g} fps in rounds {misses}')


def benchmark(source, rounds, prior, minimum=None, output=None):
    info = json.loads(subprocess.check_output([
        'ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries',
        'stream=codec_name,width,height,profile', '-of', 'json', source]))
    stream = info['streams'][0]
    if stream['codec_name'] != 'h264':
        raise ValueError('Expected a nonempty H.264 MP4 track')
    programs = {}
    for threads in (1, 0):
        programs[f'ffmpeg-{threads or "auto"}'] = [
            'ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-threads:v', str(threads),
            '-i', source, '-map', '0:v:0', '-fps_mode', 'passthrough', '-enc_time_base',
            'demux', '-threads:v', '1', '-pix_fmt', 'yuv420p', '-f', 'rawvideo', '-']
    programs['rffmpeg'] = command(source)
    if prior:
        programs['prior'] = [prior, *command(source)[1:]]
    expected = None
    for name, args in programs.items():
        result = digest(args)
        if expected is not None and result != expected:
            raise ValueError(f'Decoded frame hash mismatch for {name}')
        expected = result
    frames = frame_count(expected[1], stream['width'], stream['height'])
    print(stream, 'decoded frames', frames, 'YUV SHA-256', expected[0])
    names = list(programs)
    results = {name: [] for name in names}
    for _ in range(rounds):
        for name in names:
            initial = cpu()
            start = time.perf_counter()
            subprocess.run(programs[name], stdout=subprocess.DEVNULL, check=True)
            results[name].append((time.perf_counter() - start, cpu() - initial))
        names = names[1:] + names[:1]
    if digest(programs['rffmpeg']) != expected:
        raise ValueError('Decoded frame hash mismatch after timing')
    report(results, frames, minimum, output)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path)
    parser.add_argument('--rounds', type=int, default=6)
    parser.add_argument('--prior', type=Path)
    parser.add_argument('--min-fps', type=float, help='require every rffmpeg run to exceed this rate')
    parser.add_argument('--csv', type=Path, help='save individual timings')
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error('Expected a positive round count')
    if args.min_fps is not None and (not math.isfinite(args.min_fps) or args.min_fps <= 0):
        parser.error('Expected a positive finite frame rate')
    benchmark(args.input, args.rounds, args.prior, args.min_fps, args.csv)
