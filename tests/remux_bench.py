"""Alternate named-file remuxes with warm input and verify packet data before timing."""
import argparse
import json
from pathlib import Path
from statistics import median
import subprocess
import tempfile
from time import perf_counter_ns

ROOT = Path(__file__).resolve().parents[1]


def packets(path):
    report = json.loads(subprocess.check_output([
        'ffprobe', '-v', 'error', '-show_data_hash', 'sha256', '-show_entries',
        'packet=stream_index,data_hash,pts,dts:stream=time_base,codec_name', '-of', 'json', path]))
    # Muxers can interleave streams differently. Compare each stream in decode order.
    streams = report['streams']
    payloads = [[] for _ in streams]
    for p in report['packets']:
        payloads[p['stream_index']].append((p['data_hash'], p['pts'], p['dts']))
    if not streams or not all(payloads):
        raise ValueError('Expected a nonempty packet list for each stream')
    return streams, payloads


def benchmark(source, dest, rounds, reference):
    current = ROOT / 'build/rffmpeg'
    cmd = [current, '-i', source, '-c', 'copy', dest]
    if reference:
        other = [reference, *cmd[1:]]
    else:
        other = ['ffmpeg', '-v', 'error', '-i', source, '-map', '0',
                 '-c', 'copy', '-movflags', '+faststart', dest]
    expected = packets(source)
    pair = [cmd, other]
    times = [[], []]
    for step in range(rounds + 2):
        for i in ((0, 1) if step % 2 == 0 else (1, 0)):
            start = perf_counter_ns()
            subprocess.run(pair[i], check=True, stdin=subprocess.DEVNULL)
            elapsed = (perf_counter_ns() - start) / 1e6
            if step == 0:
                if packets(dest) != expected:
                    raise ValueError(f'Packet hash, timestamp, or stream mismatch: {pair[i][0]}')
                with dest.open('rb') as f:
                    while True:
                        header = f.read(8)
                        if len(header) < 8 or header[4:] == b'mdat':
                            raise ValueError('Expected moov before mdat')
                        if header[4:] == b'moov':
                            break
                        size = int.from_bytes(header[:4], 'big')
                        if size < 8:
                            raise ValueError('Unexpected top-level box size')
                        f.seek(size - 8, 1)
            if step >= 2:
                times[i].append(elapsed)
            dest.unlink()
    size = source.stat().st_size / (1024 * 1024)
    print(f'{size:.2f} MiB, {rounds} runs each, median wall time including startup, no fsync')
    for args, series in zip(pair, times):
        print(f'{args[0]}: {median(series):.3f} ms')
    print(f'Reference / current: {median(times[1]) / median(times[0]):.2f}x')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path)
    parser.add_argument('--rounds', type=int, default=10)
    parser.add_argument('--reference', type=Path, help='Compare with a previous rffmpeg binary')
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error('Use at least one timed round')
    with tempfile.TemporaryDirectory(dir=ROOT / 'build') as folder:
        benchmark(args.input, Path(folder) / 'out.mp4', args.rounds, args.reference)
