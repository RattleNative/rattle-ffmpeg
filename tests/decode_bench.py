"""Check decoded YUV output before timing single-thread and automatic H.264 decoding."""
import argparse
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
        result = hashlib.file_digest(proc.stdout, 'sha256').hexdigest()
        if proc.wait():
            raise subprocess.CalledProcessError(proc.returncode, args)
    return result


def cpu():
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return usage.ru_utime + usage.ru_stime


def benchmark(source, rounds, prior):
    info = json.loads(subprocess.check_output([
        'ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries',
        'stream=codec_name,width,height,nb_frames,profile', '-of', 'json', source]))
    stream = info['streams'][0]
    frames = int(stream['nb_frames'])
    if stream['codec_name'] != 'h264' or frames < 1:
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
    print(stream, 'YUV SHA-256', expected)
    names = list(programs)
    results = {name: [] for name in names}
    for _ in range(rounds):
        for name in names:
            initial = cpu()
            start = time.perf_counter()
            subprocess.run(programs[name], stdout=subprocess.DEVNULL, check=True)
            results[name].append((time.perf_counter() - start, cpu() - initial))
        names = names[1:] + names[:1]
    print('program,median_ms,cpu_ms,fps')
    for name, series in results.items():
        wall, work = map(median, zip(*series))
        print(f'{name},{1000*wall:.2f},{1000*work:.2f},{frames/wall:.2f}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path)
    parser.add_argument('--rounds', type=int, default=6)
    parser.add_argument('--prior', type=Path)
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error('Expected a positive round count')
    benchmark(args.input, args.rounds, args.prior)
