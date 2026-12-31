"""Generate local media, check probe output and optionally time both CLIs."""
import argparse
import json
from pathlib import Path
from statistics import median
import struct
import subprocess
import tempfile
from time import perf_counter_ns
from clip import check_clip, reject_clip
from hls import check_hls, check_layouts, reject_hls
from outputs import check_outputs
from raw import check_raw
from avc_decode import check_decode
from high_profile import check_high

ROOT = Path(__file__).resolve().parents[1]
FIELDS = 'stream=index,time_base,codec_type,codec_tag_string,width,height:format=size,duration'


def commands(path):
    return [[ROOT / 'build/rffprobe', path],
            ['ffprobe', '-v', 'error', '-show_entries', FIELDS, '-of', 'json', path]]


def packet_commands(path):
    return [[ROOT / 'build/rffprobe', '-show_packets', path],
            ['ffprobe', '-v', 'error', '-show_entries', 'packet=stream_index,pos,size,flags,dts,pts',
             '-of', 'json', path]]


def extraction_commands(path, video=False):
    args = ['-i', path, '-vn', '-c:a', 'copy', '-f', 'adts', '-']
    if video:
        args = ['-i', path, '-an', '-c:v', 'copy', '-f', 'h264', '-']
    return [[ROOT / 'build/rffmpeg', *args], ['ffmpeg', '-v', 'error', *args]]


def extract(path, valid=True, video=False):
    ours, reference = extraction_commands(path, video)
    result = subprocess.run(ours, capture_output=True, timeout=10)
    if not valid:
        if result.returncode != 1 or result.stdout:
            raise AssertionError((path, result.returncode, len(result.stdout)))
        return
    result.check_returncode()
    ref = subprocess.check_output(reference, timeout=10)
    if not ref or result.stdout != ref:
        raise AssertionError((path, len(result.stdout), len(ref)))
    print('H.264' if video else 'AAC', 'byte match', path.name, len(ref))


def reject_remux(path):
    result = subprocess.run([ROOT / 'build/rffmpeg', '-i', path, '-c', 'copy',
                             '-f', 'mp4', '-'], capture_output=True, timeout=5)
    if result.returncode != 1 or result.stdout:
        raise AssertionError(('unexpected remux output', path, len(result.stdout)))


def remux(path):
    output = path.with_suffix('.copy.mp4')
    with output.open('wb') as target:
        subprocess.run([ROOT / 'build/rffmpeg', '-i', path, '-c', 'copy',
                        '-f', 'mp4', '-'], stdout=target, check=True, timeout=10)
    data = output.read_bytes()
    ftyp = int.from_bytes(data[:4])
    mdat = ftyp + int.from_bytes(data[ftyp:ftyp+4])
    if (data[4:8], data[ftyp+4:ftyp+8], data[mdat+4:mdat+8]) != (b'ftyp', b'moov', b'mdat'):
        raise AssertionError('unexpected MP4 layout')
    if mdat + int.from_bytes(data[mdat+8:mdat+16]) != len(data):
        raise AssertionError('incorrect mdat length')
    probe = ['ffprobe', '-v', 'error', '-show_data_hash', 'sha256', '-show_entries',
             'packet=stream_index,pts,dts,duration,size,flags,data_hash:stream=codec_name,time_base',
             '-of', 'json']
    before, after = [json.loads(subprocess.check_output([*probe, item], timeout=10))
                     for item in (path, output)]
    if not before['packets'] or before != after or 'data_hash' not in before['packets'][0]:
        raise AssertionError(('remux mismatch', path))
    print('MP4 packet hashes and timing match', path.name)


def padded_chunks(path):
    """Insert unreferenced bytes between chunks of the generated two-track fixture."""
    data = bytearray(path.read_bytes())
    mdat = data.index(b'mdat') - 4
    moov = data.index(b'moov') - 4
    entries = []
    cursor = moov
    for _ in range(2):
        table = data.index(b'stco', cursor)
        count, = struct.unpack_from('>I', data, table + 8)
        cursor = table + 12 + count * 4
        for entry in range(table + 12, cursor, 4):
            pos, = struct.unpack_from('>I', data, entry)
            entries.append((pos, entry))
    gap = b'unreferenced-padding' * 16384
    split = sorted(entries)[len(entries) // 2][0]
    for pos, entry in entries:
        if pos >= split:
            struct.pack_into('>I', data, entry, pos + len(gap))
    size, = struct.unpack_from('>I', data, mdat)
    struct.pack_into('>I', data, mdat, size + len(gap))
    data[split:split] = gap
    padded = path.with_name('padded.mp4')
    padded.write_bytes(data)
    remux(padded)
    if padded.with_suffix('.copy.mp4').read_bytes() != path.with_suffix('.copy.mp4').read_bytes():
        raise AssertionError('remux retained unreferenced padding')
    check_clip(padded, '0.95', '0.5', 24, 48)
    check_hls(padded, "0.8", [24, 24, 24, 18])


def compare(path):
    ours, ref = [json.loads(subprocess.check_output(cmd, timeout=10)) for cmd in commands(path)]
    if ours != ref:
        raise AssertionError((path, ours, ref))
    compare_packets(path)


def compare_packets(path):
    packets, reference = [json.loads(subprocess.check_output(cmd, timeout=10))['packets']
                          for cmd in packet_commands(path)]
    fields = ['stream_index', 'pos', 'size', 'dts', 'pts']
    expected = [{k: p[k] for k in fields} for p in reference]
    for row, packet in zip(expected, reference):
        row['key_frame'] = 'K' in packet['flags']
    expected.sort(key=lambda p: int(p['pos']))
    if packets != expected:
        for actual, target in zip(packets, expected):
            if actual != target:
                raise AssertionError((path, actual, target))
        raise AssertionError((path, len(packets), len(expected)))
    print('match', path.name, len(packets), 'packets')


def reject(path, *options):
    result = subprocess.run([ROOT / 'build/rffprobe', *options, path], capture_output=True, timeout=3)
    if result.returncode != 1 or result.stdout:
        raise AssertionError((path, result))


def bench(pair, rounds):
    times = [[], []]
    for iteration in range(rounds + 2):
        for i in ((0, 1) if iteration % 2 == 0 else (1, 0)):
            start = perf_counter_ns()
            subprocess.run(pair[i], stdout=subprocess.DEVNULL, check=True)
            elapsed = perf_counter_ns() - start
            if iteration >= 2:
                times[i].append(elapsed / 1e6)
    ours, ref = map(median, times)
    print(f'{rounds} warm runs, median wall time including process launch')
    print(f'{Path(pair[0][0]).name} {ours:.3f} ms, {pair[1][0]} {ref:.3f} ms, ratio {ref/ours:.2f}x')


def check(folder, rounds):
    check_raw(folder)
    check_decode(folder)
    check_high(folder)
    av = folder / 'movie.mp4'
    ff = ['ffmpeg', '-nostdin', '-v', 'error']
    subprocess.run(ff + ['-f', 'lavfi', '-i', 'testsrc2=s=640x360:r=30:d=3',
                         '-f', 'lavfi', '-i', 'sine=d=3', '-c:v', 'libx264',
                         '-g', '24', '-threads', '2', '-c:a', 'aac', av], check=True)
    compare(av)
    check_outputs(av)
    extract(av)
    remux(av)
    padded_chunks(av)
    for start, length in [("-1", "1"), ("0", "0"), ("x", "1"), ("1", "0.0000001"),
                          ("", "1"), ("1", "9223372036854775808")]:
        reject_clip(av, start, length, 2)
    reject_clip(av, "3", "1", 1)
    check_clip(av, "0.799999", "0.000002", 0, 48)
    check_clip(av, "0.95", "0.5", 24, 48)
    check_hls(av, "0.8", [24, 24, 24, 18])
    check_layouts(av)
    reject_hls(av, "0", 2)
    extract(av, video=True)
    for name, flags in [('audio.m4a', ['-vn']), ('video.mp4', ['-an']),
                        ('signed.mp4', ['-an', '-movflags', '+negative_cts_offsets']),
                        ('fast.mp4', ['-movflags', '+faststart']),
                        ('fragmented.mp4', ['-movflags', 'frag_keyframe+empty_moov'])]:
        path = folder / name
        subprocess.run(ff + ['-i', av, '-c', 'copy', *flags, path], check=True)
        if name == 'fragmented.mp4':
            reject(path)
            reject_remux(path)
        else:
            compare(path)
            remux(path)

    for name in ['video.mp4', 'signed.mp4', 'fast.mp4']:
        extract(folder / name, video=True)
    extract(folder / 'audio.m4a', valid=False, video=True)
    check_clip(folder / "video.mp4", "0", "0.8", 0, 24)
    check_hls(folder / "video.mp4", "1", [48, 42])
    check_hls(folder / "fast.mp4", "4", [90])
    check_hls(folder / "signed.mp4", "0.8", [24, 24, 24, 18])
    reject_hls(folder / "audio.m4a", "2", 1)
    reject_hls(folder / "fragmented.mp4", "2", 1)
    check_clip(folder / "signed.mp4", "0.8", "1.6", 24, 72)
    check_clip(folder / "fast.mp4", "2.56", "10", 72, 90)
    reject_clip(folder / 'audio.m4a', "0", "1", 1)
    reject_clip(folder / 'fragmented.mp4', "0", "1", 1)
    extract(folder / 'audio.m4a')
    extract(folder / 'fast.mp4')
    extract(folder / 'video.mp4', valid=False)
    stereo = folder / 'stereo.m4a'
    subprocess.run(ff + ['-f', 'lavfi', '-i', 'sine=d=1:r=48000', '-ac', '2',
                         '-c:a', 'aac', stereo], check=True)
    extract(stereo)
    slices = folder / 'slices.mp4'
    subprocess.run(ff + ['-f', 'lavfi', '-i', 'testsrc2=s=320x240:r=24:d=1',
                         '-c:v', 'libx264', '-x264-params', 'slices=4:aud=1',
                         '-threads', '2', '-g', '8', slices], check=True)
    extract(slices, video=True)
    delayed = folder / 'delayed.mp4'
    subprocess.run(ff + ['-i', av, '-itsoffset', '0.25', '-i', av, '-map', '0:v',
                         '-map', '1:a', '-movie_timescale', '1000', '-c', 'copy', delayed],
                   check=True)
    # mvhd duration and ffprobe's aggregate duration may differ for delayed tracks.
    compare_packets(delayed)
    remux(delayed)
    check_clip(delayed, "0", "0.7", 0, 24)
    data = av.read_bytes()
    bad_video = folder / 'invalid-avc.mp4'
    config = data.index(b'avcC', data.index(b'moov')) + 4
    packets = json.loads(subprocess.check_output(packet_commands(av)[0]))['packets']
    first = next(int(p['pos']) for p in packets if p['stream_index'] == 0)
    for offset, replacement in [
            (config, b'\x02'), (config + 4, b'\xfe'), (config + 5, b'\xe0'),
            (config + 6, b'\xff\xff'), (first, bytes(4)), (first, b'\xff' * 4),
            (first + 4, b'\x80')]:
        changed = bytearray(data)
        changed[offset:offset + len(replacement)] = replacement
        bad_video.write_bytes(changed)
        extract(bad_video, valid=False, video=True)
    print('rejected 7 invalid AVC configurations and first samples')
    multi = folder / 'multi.mp4'
    subprocess.run(ff + ['-i', av, '-map', '0:a', '-map', '0:a', '-c', 'copy', multi],
                   check=True)
    extract(multi, valid=False)
    invalid = folder / 'invalid-audio.mp4'
    esds = data.index(b'esds', data.index(b'moov'))
    for offset, value in [(4, 1), (8, 9), (9, 127)]:
        changed = bytearray(data)
        changed[esds + offset] = value
        invalid.write_bytes(changed)
        extract(invalid, valid=False)
    print('rejected multiple tracks, video only and 3 malformed audio descriptors')
    large = folder / 'large.mp4'
    # A sparse extended-size free box exercises 64-bit seeks without 4 GiB of I/O.
    with large.open('wb') as f:
        moov = data.index(b'moov') - 4
        f.write(data[:moov])
        f.write(struct.pack('>I4sQ', 1, b'free', 2**32))
        f.seek(moov + 2**32)
        f.write(data[moov:])
        f.write(struct.pack('>I4s', 0, b'free'))
    compare(large)
    # Relocate video-only media past 4 GiB and promote stco to co64.
    video = (folder / 'video.mp4').read_bytes()
    split = video.index(b'mdat') - 4
    trailer = bytearray(video[video.index(b'moov') - 4:])
    offset = trailer.index(b'stco')
    count, = struct.unpack_from('>I', trailer, offset + 8)
    for box in [b'moov', b'trak', b'mdia', b'minf', b'stbl', b'stco']:
        start = trailer.index(box) - 4
        length, = struct.unpack_from('>I', trailer, start)
        struct.pack_into('>I', trailer, start, length + 4 * count)
    trailer[offset:offset+4] = b'co64'
    entries = offset + 12
    positions = struct.unpack_from(f'>{count}I', trailer, entries)
    trailer[entries:entries+4*count] = b''.join(
        struct.pack('>Q', pos + 2**32) for pos in positions)
    relocated = folder / 'co64.mp4'
    with relocated.open('wb') as f:
        f.write(video[:split])
        f.write(struct.pack('>I4sQ', 1, b'free', 2**32))
        f.seek(split + 2**32)
        f.write(video[split:video.index(b'moov') - 4])
        f.write(trailer)
    compare(relocated)
    remux(relocated)
    tail = data.index(b'mvhd')
    # Expand creation time, modification time and duration for mvhd v1.
    v1 = bytearray(data)
    for start in [data.index(b'moov') - 4, tail - 4]:
        length, = struct.unpack_from('>I', data, start)
        struct.pack_into('>I', v1, start, length + 12)
    v1[tail+4] = 1
    for offset in (20, 12, 8):
        v1[tail+offset:tail+offset] = bytes(4)
    version1 = folder / 'version1.mp4'
    version1.write_bytes(v1)
    compare(version1)
    broken = folder / 'bad.mp4'
    for buf in (b'', data[:7], data[:-1], b'\0\0\0\x07free', b'\0\0\0\x01free',
                data[:tail-4] + b'\xff'*4 + data[tail:],
                data[:tail+16] + bytes(4) + data[tail+20:]):
        broken.write_bytes(buf)
        reject(broken)
        reject_remux(broken)
    for tag, offset, value in [
            (b'ctts', 4, 0x02000000),   # unsupported version
            (b'ctts', 12, 0),           # empty composition run
            (b'ctts', 12, 91),          # too many offsets
            (b'stts', 12, 0),           # empty time run
            (b'stts', 12, 91),          # too many timestamps
            (b'stts', 12, 89),          # missing timestamp
            (b'elst', 8, 2),            # unsupported edit sequence
            (b'stss', 12, 0),           # sample numbers begin at one
            (b'stss', 16, 1),           # duplicate sync sample
            (b'stss', 16, 1000),        # nonexistent sample
            (b'stsz', 12, 0xffffffff),  # excessive sample count
            (b'stsz', 16, 0),           # zero-length sample
            (b'stsc', 12, 2),           # missing first chunk
            (b'stsc', 16, 0),           # no samples per chunk
            (b'stsc', 20, 2),           # unknown sample description
            (b'stco', 12, 1),           # points into ftyp
            (b'stco', 12, len(data)),   # beyond media
            (b'stco', 16, 48)]:         # overlaps first chunk
        modified = bytearray(data)
        struct.pack_into('>I', modified, data.index(tag, moov) + offset, value)
        broken.write_bytes(modified)
        reject_clip(broken, "0", "1", 1)
        reject(broken, '-show_packets')
        reject_remux(broken)
    print('rejected 18 invalid sample tables')
    reject(folder / 'missing.mp4')
    print('rejected fragmented, missing and 7 malformed inputs')
    if rounds:
        print('Version only')
        bench([[commands(av)[0][0], '-version'], ['ffprobe', '-version']], rounds)
        print('MP4 metadata')
        bench(commands(av), rounds)
        audio = folder / 'long.m4a'
        subprocess.run(ff + ['-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=mono',
                             '-t', '600', '-c:a', 'aac', audio], check=True)
        compare(audio)
        print('10-minute AAC packet listing')
        bench(packet_commands(audio), rounds)
        extract(audio)
        print('10-minute AAC to ADTS')
        bench(extraction_commands(audio), rounds)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--bench', type=int, default=0, metavar='ROUNDS')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp), args.bench)
