"""Check fMP4 EVENT playlists, sample identity and the shared A/V clock."""
from fractions import Fraction
from math import ceil
import subprocess

from clip import TOOL, frames, packets


def command(src, dest, interval):
    return [TOOL, '-i', src, '-c', 'copy', '-f', 'hls', '-hls_time', interval,
            '-hls_segment_type', 'fmp4', dest / 'index.m3u8']


def check_hls(src, interval, lengths):
    dest = src.with_suffix('.hls')
    cmd = command(src, dest, interval)
    subprocess.run(cmd, check=True, timeout=10)
    playlist = dest / 'index.m3u8'
    data = playlist.read_text()
    lines = data.splitlines()
    assert lines[:3] == ['#EXTM3U', '#EXT-X-VERSION:7', '#EXT-X-PLAYLIST-TYPE:EVENT']
    before = packets(src)
    durations = [Fraction(n, 30) for n in lengths]
    # The packager keeps complete AAC samples, including encoder padding.
    for i, stream in enumerate(before['streams']):
        if stream['codec_type'] == 'audio':
            p = next(p for p in reversed(before['packets']) if p['stream_index'] == i)
            end = (p['pts'] + p['duration']) * Fraction(stream['time_base'])
            durations[-1] = max(durations[-1], end - sum(durations[:-1]))
    assert lines[3] == '#EXT-X-TARGETDURATION:' + str(ceil(max(durations)))
    assert lines[4] == '#EXT-X-MAP:URI="init.mp4"'
    assert lines[-1] == '#EXT-X-ENDLIST'
    assert len(lines) == 6 + 2 * len(lengths)
    init = (dest / 'init.mp4').read_bytes()
    combined = dest / 'combined.mp4'
    with combined.open('wb') as out:
        out.write(init)
        for i, count in enumerate(lengths):
            assert lines[5 + 2*i] == f'#EXTINF:{float(durations[i]):.6f},'
            assert lines[6 + 2*i] == f's{i}.m4s'
            segment = (dest / f's{i}.m4s').read_bytes()
            out.write(segment)
            single = dest / 'single.mp4'
            single.write_bytes(init + segment)
            assert len(frames(single)) == count
    after = packets(combined)
    assert before['streams'] == after['streams']
    shifts = []
    for i, stream in enumerate(before['streams']):
        a, b = [[p for p in x['packets'] if p['stream_index'] == i] for x in (before, after)]
        assert len(a) == len(b)
        shift = b[0]['dts'] - a[0]['dts']
        shifts.append(shift * Fraction(stream['time_base']))
        for original, copy in zip(a, b):
            assert original['data_hash'] == copy['data_hash']
            assert ('K' in original['flags']) == ('K' in copy['flags'])
            for key in ('pts', 'dts'):
                assert copy[key] - original[key] == shift
    assert max(shifts) - min(shifts) < Fraction(1, 10000)
    assert frames(playlist) == frames(src)
    subprocess.run(['ffmpeg', '-v', 'error', '-xerror', '-i', playlist, '-f', 'null', '-'],
                   check=True, timeout=10)
    assert subprocess.run(cmd, capture_output=True, timeout=5).returncode == 1
    assert playlist.read_text() == data
    print('HLS match', src.name, len(lengths), 'segments')


def reject_hls(src, interval, code):
    dest = src.with_suffix('.rejected')
    result = subprocess.run(command(src, dest, interval), capture_output=True, timeout=5)
    assert result.returncode == code and not dest.exists(), result


def check_layouts(src):
    # 100 frames take 3.336666... seconds. Rounding up must not cut early.
    fractional = src.with_name('fractional.mp4')
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=s=16x16:r=30000/1001',
                    '-frames:v', '201', '-c:v', 'libx264', '-threads', '1', '-bf', '0',
                    '-g', '100', fractional], check=True, timeout=10)
    for interval, first in [('3.336666', 100), ('3.336667', 200)]:
        dest = src.parent / f'fractional-{interval}'
        subprocess.run(command(fractional, dest, interval), check=True, timeout=10)
        single = dest / 'first.mp4'
        single.write_bytes((dest / 'init.mp4').read_bytes() + (dest / 's0.m4s').read_bytes())
        assert len(frames(single)) == first

    # Three hours of 1 fps video at a 1 GHz clock. The final timestamp
    # fits in microseconds even though multiplying all ticks first overflows.
    long_clip = src.with_name('long-clock.mp4')
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=s=16x16:r=1:d=10800',
                    '-c:v', 'libx264', '-threads', '1', '-bf', '0', '-video_track_timescale',
                    '1000000000', '-use_editlist', '0', long_clip], check=True, timeout=15)
    dest = long_clip.with_suffix('.hls')
    subprocess.run(command(long_clip, dest, '10800'), check=True, timeout=10)
    assert '#EXTINF:10800.000000,' in (dest / 'index.m3u8').read_text().splitlines()

    data = src.read_bytes()
    for track, tag in enumerate((b'avc1', b'mp4a')):
        entry = data.index(tag, data.index(b'moov')) + 10
        url = data.rindex(b'url ', 0, entry)
        assert data[entry:entry+2] == b'\0\1' and data[url+7] == 1
        for name, pos, value in [('external', url+7, 0), ('missing', entry+1, 2),
                                 ('zero', entry+1, 0)]:
            bad = src.with_name(f'{name}-{track}.mp4')
            bad.write_bytes(data[:pos] + bytes([value]) + data[pos+1:])
            reject_hls(bad, '1', 1)

    for duration in ('3.05', '3.15'):
        tail = src.with_name(f'audio-tail-{duration}.mp4')
        subprocess.run(['ffmpeg', '-v', 'error', '-i', src, '-f', 'lavfi', '-i',
                        f'anullsrc=r=48000:cl=mono:d={duration}', '-map', '0:v', '-map', '1:a',
                        '-c:v', 'copy', '-c:a', 'aac', tail], check=True, timeout=10)
        if duration == '3.15':
            reject_hls(tail, '4', 1)
        else:
            check_hls(tail, '4', [90])

    # HLS builds a new init segment and can ignore top-level user metadata.
    tagged = src.with_name('uuid.mp4')
    tagged.write_bytes(src.read_bytes() + (28).to_bytes(4, 'big') + b'uuid' + bytes(range(16)) + b'test')
    check_hls(tagged, '0.8', [24, 24, 24, 18])

    # A valid input may put audio first even though fragment data starts with video.
    reverse = src.with_name('audio-first.mp4')
    subprocess.run(['ffmpeg', '-v', 'error', '-i', src, '-map', '0:a', '-map', '0:v',
                    '-c', 'copy', reverse], check=True, timeout=10)
    check_hls(reverse, '0.8', [24, 24, 24, 18])

    # A video-only run spanning several scratch reads and a short tail.
    large = src.with_name('long-run.mp4')
    subprocess.run(['ffmpeg', '-v', 'error', '-i', src, '-an', '-c:v', 'libx264',
                    '-qp', '0', '-g', '90', '-threads', '2', large], check=True, timeout=15)
    assert large.stat().st_size > 512 * 1024
    check_hls(large, '4', [90])

    data = src.read_bytes()
    first = data.index(b'stco', data.index(b'moov')) + 12
    second = data.index(b'stco', first) + 12
    for name, start, replacement in [
            ('cross-track', second, data[first:first+4]),
            ('outside-media', first, bytes(4)),
            ('reversed-chunks', first, data[first+4:first+8] + data[first:first+4])]:
        broken = src.with_name(name + '.mp4')
        broken.write_bytes(data[:start] + replacement + data[start+len(replacement):])
        reject_hls(broken, '0.8', 1)
