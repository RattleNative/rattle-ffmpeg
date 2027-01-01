"""Compare a pinned FATE subset against upstream framecrc and local FFmpeg."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.request import urlopen
import zlib

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / 'build/fate'
TOOL = ROOT / 'build/rffmpeg'
VERSION = 'n7.1'
BASE = 'https://fate-suite.ffmpeg.org/h264-conformance/'
REF = f'https://raw.githubusercontent.com/FFmpeg/FFmpeg/{VERSION}/tests/ref/fate/h264-conformance-'


def parse_manifest(text):
    entries = {}
    for line in text.splitlines():
        digest, name = line.split()
        if not re.fullmatch(r'[0-9a-f]{64}', digest) or not re.fullmatch(
                r'[a-zA-Z0-9_-]+[.](264|jsv|avc|h264|26l)([.]crc)?', name):
            raise ValueError(f'Invalid manifest entry: {line}')
        if name in entries:
            raise ValueError(f'Duplicate manifest entry: {name}')
        entries[name] = digest
    samples = {name for name in entries if not name.endswith('.crc')}
    references = {name[:-4] for name in entries if name.endswith('.crc')}
    if not samples or samples != references:
        raise ValueError('Expected a nonempty set of paired samples and frame checksums')
    return [(digest, name) for name, digest in entries.items()]


def upstream_url(name):
    sample = name.removesuffix('.crc')
    frext = sample.startswith(('Freh', 'FREXT'))
    if name.endswith('.crc'):
        case = Path(sample).stem.lower()
        # FATE names the full Motorola streams by entropy coder. Level
        # variants retain the original CAMP and CVMP filename prefixes.
        if sample.endswith('_full.26l'):
            case = case.replace('camp_mot_', 'cabac_mot_', 1)
        elif sample.endswith('_full_B.26l'):
            case = case.replace('cvmp_mot_', 'cavlc_mot_', 1)
        return REF + ('frext-' if frext else '') + case
    return BASE + ('FRext/' if frext else '') + sample


def checked_file(entry):
    digest, name = entry
    target = CACHE / name
    if not target.exists():
        url = upstream_url(name)
        with urlopen(url, timeout=60) as response:
            data = response.read()
        if sha256(data).hexdigest() != digest:
            raise ValueError(f'Unexpected download for {name}')
        target.write_bytes(data)
    if sha256(target.read_bytes()).hexdigest() != digest:
        raise ValueError(f'Unexpected cache contents for {name}')


def first_difference(actual, expected):
    return next((i for i, (a, b) in enumerate(zip(actual, expected)) if a != b),
                min(len(actual), len(expected)))


def compare(name, tmp):
    source = CACHE / name
    rows = [line.split(',') for line in (CACHE / (name+'.crc')).read_text().splitlines()
            if line and not line.startswith('#')]
    if not rows or any(len(row) < 6 or int(row[4]) <= 0 for row in rows):
        raise ValueError(f'Invalid frame checksums for {name}')
    # Use the original Annex B stream for the oracle. Only the native tool
    # needs the MP4 wrapper. No sample is trimmed or re-encoded.
    ff = ['ffmpeg', '-nostdin', '-v', 'error', '-f', 'h264', '-i', source, '-an']
    mp4 = tmp / (name+'.mp4')
    subprocess.run(ff + ['-c:v', 'copy', mp4], check=True, timeout=60)
    run = subprocess.run([TOOL, '-i', mp4, '-an', '-pix_fmt', 'yuv420p', '-f', 'rawvideo', '-'],
                         capture_output=True, timeout=60)
    result = dict(sample=name, frames=len(rows), emitted_bytes=len(run.stdout),
                  exit_code=run.returncode, matched_frames=0)
    if run.returncode not in (0, 1):
        return dict(result, status='error')
    expected = subprocess.check_output(ff + ['-fps_mode', 'passthrough', '-enc_time_base', 'demux',
                                             '-pix_fmt', 'yuv420p', '-f', 'rawvideo', '-'], timeout=60)
    offset = 0
    boundaries = [0]
    for i, row in enumerate(rows):
        end = offset + int(row[4])
        frame = expected[offset:end]
        if len(frame) != end-offset or zlib.adler32(frame, 0) != int(row[5], 16):
            return dict(result, status='oracle-mismatch', frame=i)
        if end <= len(run.stdout) and run.stdout[offset:end] == frame:
            result['matched_frames'] += 1
        offset = end
        boundaries.append(end)
    if offset != len(expected):
        return dict(result, status='oracle-mismatch')
    if run.returncode == 1:
        if run.stdout == expected[:len(run.stdout)] and len(run.stdout) in boundaries:
            return dict(result, status='rejected')
    if run.returncode or run.stdout != expected:
        return dict(result, status='mismatch', first_byte=first_difference(run.stdout, expected))
    return dict(result, status='pass', yuv_sha256=sha256(expected).hexdigest())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--regression', action='store_true',
                        help='Run the same strict checks as the default command')
    parser.add_argument('--extended', action='store_true',
                        help='Include any extra pinned inputs and write the extended report')
    args = parser.parse_args()
    manifest = Path(__file__).with_name('fate-h264.sha256').read_text()
    if args.extended:
        manifest += Path(__file__).with_name('fate-h264-extra.sha256').read_text()
    entries = parse_manifest(manifest)
    CACHE.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(checked_file, entries))
    with tempfile.TemporaryDirectory() as folder:
        cases = [compare(name, Path(folder)) for _, name in entries if not name.endswith('.crc')]
    passed = [case for case in cases if case['status'] == 'pass']
    report = dict(ffmpeg=subprocess.check_output(['ffmpeg', '-version'], text=True).splitlines()[0],
                  upstream=VERSION, decoder_sha256=sha256(TOOL.read_bytes()).hexdigest(),
                  passed=len(passed), total=len(cases), passed_frames=sum(c['frames'] for c in passed),
                  cases=cases)
    dest = ROOT / 'build' / ('fate-h264-extended.json' if args.extended else 'fate-h264.json')
    dest.write_text(json.dumps(report, indent=2) + '\n')
    for case in cases:
        print(case['status'], case['sample'], f"{case['matched_frames']}/{case['frames']}")
    print(f"{len(passed)}/{len(cases)} complete streams, {report['passed_frames']} frames. {dest}")
    return int(len(passed) != len(cases))


if __name__ == '__main__':
    raise SystemExit(main())
