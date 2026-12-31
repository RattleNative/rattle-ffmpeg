"""Check named output behavior for each stream copy mode."""
from pathlib import Path
import subprocess

TOOL = Path(__file__).resolve().parents[1] / 'build/rffmpeg'


def run(args, dest, status=0):
    result = subprocess.run([TOOL, *args, dest], capture_output=True, timeout=10)
    if result.returncode != status or (dest != '-' and result.stdout):
        raise AssertionError((args, dest, result.returncode, result.stderr))
    return result.stdout


def check_outputs(path):
    for flag, message in [('--help', b'OUTPUT.mp4'), ('-h', b'stdout'),
                          ('-version', b'rffmpeg version')]:
        if message not in subprocess.check_output([TOOL, flag], timeout=5):
            raise AssertionError(flag)
    base = ['-i', path]
    mp4 = ['-c', 'copy', '-f', 'mp4']
    cases = [
        ('copy.mp4', [*base, *mp4]),
        ('clip.mp4', ['-ss', '0.9', *base, '-t', '0.5', *mp4]),
        ('video.h264', [*base, '-an', '-c:v', 'copy', '-f', 'h264']),
        ('audio.aac', [*base, '-vn', '-c:a', 'copy', '-f', 'adts']),
    ]
    original = path.read_bytes()
    for name, args in cases:
        dest = path.parent / ('named ' + name)
        expected = run(args, '-')
        run(args, dest)
        run(args, dest, 1)
        inferred = path.parent / ('inferred ' + name)
        run(args[:-2], inferred)
        if inferred.read_bytes() != expected:
            raise AssertionError(('inferred', name))
        run(args[:-2], inferred.with_suffix('.unknown'), 2)
        run(args[:-2], '-', 2)
        if not expected or dest.read_bytes() != expected:
            raise AssertionError(name)
    run([*base, *mp4], path, 1)
    alias = path.parent / 'alias.mp4'
    alias.symlink_to(path)
    run([*base, *mp4], alias, 1)
    if not alias.is_symlink() or path.read_bytes() != original:
        raise AssertionError('input or alias changed')
    failed = path.parent / 'failed.mp4'
    run(['-ss', '999', *base, '-t', '1', *mp4], failed, 1)
    if failed.exists():
        raise AssertionError('incomplete output left behind')
    print('named outputs match stdout and preserve existing paths')
