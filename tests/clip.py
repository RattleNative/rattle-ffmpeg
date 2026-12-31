"""Compare packet payloads and decoded frames for the 30 fps closed-GOP fixtures."""
from fractions import Fraction
import json
import subprocess
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / 'build/rffmpeg'


def command(path, start, length):
    return [TOOL, '-ss', start, '-i', path, '-t', length, '-c', 'copy', '-f', 'mp4', '-']


def packets(path):
    return json.loads(subprocess.check_output([
        'ffprobe', '-v', 'error', '-show_data_hash', 'sha256', '-show_entries',
        'stream=time_base,codec_type:packet=stream_index,pts,dts,duration,data_hash,flags',
        '-of', 'json', path], timeout=10))


def frames(path):
    data = subprocess.check_output(['ffmpeg', '-v', 'error', '-xerror', '-i', path,
                                    '-map', '0:v', '-f', 'framemd5', '-'], timeout=15)
    return [line.split(b',')[-1] for line in data.splitlines() if not line.startswith(b'#')]


def check_clip(path, start, length, first, stop):
    output = path.with_suffix('.clip.mp4')
    with output.open('wb') as target:
        subprocess.run(command(path, start, length), stdout=target, check=True, timeout=10)
    before, after = packets(path), packets(output)
    if before['streams'] != after['streams']:
        raise AssertionError('track layout or time base changed')
    for i, stream in enumerate(before['streams']):
        unit = Fraction(stream['time_base'])
        lo, hi = [round(Fraction(n, 30) / unit) for n in (first, stop)]
        expected = [p for p in before['packets'] if p['stream_index'] == i
                    and p['pts'] < hi and p['pts'] + p['duration'] > lo]
        actual = [p for p in after['packets'] if p['stream_index'] == i]
        if len(actual) != len(expected) or not actual or 'K' not in actual[0]['flags']:
            raise AssertionError((path, i, len(expected), len(actual)))
        for src, dst in zip(expected, actual):
            if (src['data_hash'] != dst['data_hash'] or src['pts'] - lo != dst['pts']
                    or src['dts'] - lo != dst['dts']):
                raise AssertionError((path, src, dst))
    if frames(path)[first:stop] != frames(output):
        raise AssertionError('decoded frames differ')
    subprocess.run(['ffmpeg', '-v', 'error', '-xerror', '-i', output, '-f', 'null', '-'],
                   timeout=10, check=True)
    print('clip matches source', path.name, first, stop)


def reject_clip(path, start, length, status):
    result = subprocess.run(command(path, start, length), capture_output=True, timeout=5)
    if result.returncode != status or result.stdout:
        raise AssertionError((path, start, length, result.returncode, len(result.stdout)))
