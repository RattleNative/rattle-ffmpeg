"""Compare deterministic raw frames against FFmpeg and check incomplete input."""
from pathlib import Path
import random
import subprocess

TOOL = Path(__file__).resolve().parents[1] / 'build/rffmpeg'


def arguments(width, height, path='-', dest='-', mode='nv12'):
    if mode == 'yuv444p':
        return ['-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{width}x{height}',
                '-i', path, '-vf', 'scale=out_color_matrix=bt709:out_range=tv',
                '-pix_fmt', mode, '-f', 'rawvideo', dest]
    filters = ['-vf', 'scale=iw/2:ih/2:flags=area'] if mode in ('yuv420p', 'half-nv12') else []
    if mode == 'half-nv12':
        mode = 'nv12'
    return ['-f', 'rawvideo', '-pix_fmt', 'yuv420p', '-s', f'{width}x{height}',
            '-i', path, *filters, '-pix_fmt', mode, '-f', 'rawvideo', dest]


def compare_raw(w, h, mode):
    size = w * h * 3
    frames = random.Random(w * h).randbytes(3 * (size if mode == 'yuv444p' else size // 2))
    args = arguments(w, h, mode=mode)
    expected = subprocess.check_output(['ffmpeg', '-v', 'error', *args], input=frames, timeout=10)
    if mode == 'half-nv12':
        planar = subprocess.check_output([TOOL, *arguments(w, h, mode='yuv420p')],
                                         input=frames, timeout=10)
        two_pass = subprocess.check_output([TOOL, *arguments(w // 2, h // 2)],
                                           input=planar, timeout=10)
        if two_pass != expected:
            raise AssertionError(('two-pass reference mismatch', w, h))
    for count in (None, 2, 3, 8):
        flags = [] if count is None else ['-filter_threads', str(count)]
        actual = subprocess.check_output([TOOL, *flags, *args], input=frames, timeout=10)
        if not expected or actual != expected:
            raise AssertionError((w, h, mode, count, len(actual), len(expected)))


def check_raw(folder):
    for w, h in [(2, 2), (14, 10), (32, 16), (66, 18), (640, 360)]:
        compare_raw(w, h, 'nv12')
    for w, h in [(4, 4), (4, 16), (64, 4), (16, 16), (20, 12), (64, 36), (132, 68), (640, 360)]:
        compare_raw(w, h, 'yuv420p')
        compare_raw(w, h, 'half-nv12')
    for w, h in [(3, 3), (17, 11), (32, 16), (131, 65), (640, 360)]:
        compare_raw(w, h, 'yuv444p')
    for count in ('0', '-1', '33', 'x'):
        result = subprocess.run([TOOL, '-filter_threads', count, *arguments(4, 4)],
                                input=bytes(24), capture_output=True, timeout=5)
        if result.returncode != 2 or result.stdout:
            raise AssertionError(count)
    # Exercise the thread limit and uneven SIMD tails on all three planes.
    raw = random.Random(32).randbytes(132 * 140 * 3)
    for mode in ('nv12', 'yuv420p', 'half-nv12', 'yuv444p'):
        args = arguments(132, 140, mode=mode)
        expected = subprocess.check_output([TOOL, *args], input=raw, timeout=10)
        actual = subprocess.check_output([TOOL, '-filter_threads', '32', *args],
                                         input=raw, timeout=10)
        if actual != expected:
            raise AssertionError(('thread limit mismatch', mode))
    path = folder / 'frames.yuv'
    dest = folder / 'out.nv12'
    path.write_bytes(bytes(range(24)))
    args = arguments(4, 4, path, dest)
    subprocess.run([TOOL, *args], check=True)
    if dest.read_bytes() != bytes([*range(16), 16, 20, 17, 21, 18, 22, 19, 23]):
        raise AssertionError('unexpected UV order')
    dest.unlink()
    for raw in (b'', bytes(23), bytes(25)):
        path.write_bytes(raw)
        result = subprocess.run([TOOL, *args], capture_output=True, timeout=5)
        if result.returncode != 1 or dest.exists():
            raise AssertionError('expected cleanup on incomplete frame')
    for w, h in [(0, 0), (1, 2), (8, 7), (16384, 16384), (2**64, 2)]:
        result = subprocess.run([TOOL, *arguments(w, h)], input=b'', capture_output=True)
        if result.returncode != 2:
            raise AssertionError((w, h))
    print('Raw transforms match FFmpeg across 26 size and format cases')
