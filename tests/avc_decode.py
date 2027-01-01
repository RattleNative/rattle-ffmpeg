"""Verify native H.264 decoding with handcrafted streams and x264 fixtures."""
from pathlib import Path
import json
import subprocess
import random

TOOL = Path(__file__).resolve().parents[1] / 'build/rffmpeg'


def ue(value):
    bits = bin(value + 1)[2:]
    return '0' * (len(bits) - 1) + bits


def pack(bits):
    padded = bits + '0' * (-len(bits) % 8)
    return int(padded, 2).to_bytes(len(padded) // 8, 'big')


def nal(header, payload):
    result = bytearray([0, 0, 0, 1, header])
    for byte in payload:
        if byte <= 3 and result[-2:] == b'\0\0':
            result.append(3)
        result.append(byte)
    return bytes(result)


def pcm_fixture(folder, crop=False):
    # 2x2 macroblocks, POC type 2, optional offsets in 4:2:0 crop units.
    window = '1' + ue(2) + ue(1) + ue(1) + ue(2) if crop else '0'
    sps = bytes([66, 0xc0, 30]) + pack(ue(0)*2 + ue(2) + ue(1) + '0' + ue(1)*2 + '11' + window + '01')
    pps = pack(ue(0)*2 + '00' + ue(0)*3 + '000' + ue(0)*3 + '1001')
    stream = nal(0x67, sps) + nal(0x68, pps)
    expected = bytearray()
    for frame in range(3):
        header = ue(0) + ue(7) + ue(0) + '0000' + ue(frame) + '00' + ue(0) + ue(1)
        payload = bytearray()
        planes = [bytearray(n*n) for n in (32, 16, 16)]
        for mb in range(4):
            payload.extend(pack(header + ue(25)))
            header = ''
            for plane, size in zip(planes, (16, 8, 8)):
                block = bytes((i + mb*43 + frame*19) % 256 for i in range(size*size))
                block = bytes([0, 0, mb]) + block[3:]
                payload.extend(block)
                for row in range(size):
                    pos = ((mb//2 * size + row)*2 + mb%2) * size
                    plane[pos:pos+size] = block[row*size:(row+1)*size]
        stream += nal(0x65, payload + b'\x80')
        if crop:
            for plane, d in zip(planes, (2, 1, 1)):
                for row in range(d, 14*d):
                    expected.extend(plane[(row*16+2)*d:(row*16+15)*d])
        else:
            expected.extend(b''.join(planes))
    path = folder / ('pcm-crop.mp4' if crop else 'pcm.mp4')
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'h264', '-i', '-', '-c', 'copy', path],
                   input=stream, check=True, timeout=10)
    return path, expected


def reference(path, skip_filter=None):
    options = ['-skip_loop_filter', skip_filter] if skip_filter else []
    return subprocess.check_output(['ffmpeg', '-v', 'error', '-xerror', *options, '-i', path,
                                    '-an', '-fps_mode', 'passthrough', '-enc_time_base', 'demux',
                                    '-pix_fmt', 'yuv420p', '-f', 'rawvideo', '-'], timeout=10)


def command(path, output='-'):
    return [TOOL, '-i', path, '-an', '-pix_fmt', 'yuv420p', '-f', 'rawvideo', output]


def check_decode(folder):
    for crop in (False, True):
        path, expected = pcm_fixture(folder, crop)
        actual = subprocess.check_output(command(path), timeout=10)
        if actual != expected or actual != reference(path):
            raise AssertionError(('I_PCM decoding mismatch', crop))
    print('I_PCM planes match source and FFmpeg')
    check_intra(folder)
    check_cabac(folder)
    check_cabac_pcm(folder)
    check_mixed_cabac_slices(folder)
    check_cabac_fields(folder)
    check_cabac_rejections(folder)
    check_cabac_skip(folder)
    check_cabac_texture(folder)
    check_cabac_inter(folder)
    check_slices(folder)
    check_slice_filter(folder)
    check_invalid_slices(folder)
    check_tiles(folder)
    check_residuals(folder)
    check_texture(folder)
    check_deblocking(folder)
    check_filter_control(folder)
    check_invalid_filters(folder)
    check_filter_qps(folder)
    check_quantizers(folder)
    check_mixed_pcm(folder)
    check_rejections(folder)
    check_skip(folder)
    check_motion(folder)
    check_constrained_intra(folder)
    check_constrained_x264(folder)
    check_weights(folder)
    check_weighted_fade(folder)
    check_poc_cycle(folder)
    check_multiple_pps(folder)
    for direct in ('spatial', 'temporal'):
        for cabac in (0, 1):
            check_b_frames(folder, direct, cabac)
    check_baseline_non_reference(folder)
    check_baseline_display_order(folder)
    check_b_order(folder)
    check_hierarchical_b(folder)
    check_fields(folder)
    check_field_boundaries(folder)
    check_field_order_cycles(folder)
    check_pair_marking(folder)
    check_paff_references(folder)
    check_paff_order(folder)
    check_mbaff_pairs(folder)
    check_mbaff_x264(folder)
    check_mbaff_inter(folder)
    check_mbaff_order(folder)
    check_mbaff_cycle(folder)
    check_mbaff_initial_fields(folder)
    check_reference_window(folder)
    check_adaptive_marking(folder)
    check_multi(folder)
    check_reference_limit(folder)
    check_shared_reference_filter(folder)
    check_reordering(folder)
    check_inter_residuals(folder)
    check_mixed_motion(folder)
    check_p_filter(folder)
    check_partitions(folder)
    check_subpartitions(folder)
    check_vector_threshold(folder)
    check_motion_rejections(folder)


def encode(path, color, qp, size='64x48'):
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                    f'color={color}:s={size}:r=3:d=1', '-c:v', 'libx264',
                    '-profile:v', 'baseline', '-qp', str(qp),
                    '-x264-params', 'keyint=1:no-deblock=1:threads=1', path], check=True)


def check_intra(folder):
    for color, qp in [('black', 12), ('gray', 24), ('white', 36),
                      ('red', 12), ('blue', 24), ('yellow', 36), ('green', 44)]:
        path = folder / f'{color}-{qp}.mp4'
        encode(path, color, qp)
        actual = subprocess.check_output(command(path), timeout=10)
        if len(actual) != 3 * 64 * 48 * 3 // 2 or actual != reference(path):
            raise AssertionError((color, qp))
    for width, height in [(62, 34), (1920, 1080)]:
        cropped = folder / f'cropped-{width}.mp4'
        encode(cropped, 'orange', 24, f'{width}x{height}')
        actual = subprocess.check_output(command(cropped), timeout=10)
        if len(actual) != 3 * width * height * 3 // 2 or actual != reference(cropped):
            raise AssertionError(('SPS crop mismatch', width, height))
    print('Intra16x16 reconstruction and SPS cropping match FFmpeg')


def check_tiles(folder):
    path = folder / 'tiles.mp4'
    # Change every macroblock and frame so stale pixels cannot pass the comparison.
    raw = bytes(25 + ((x//side*11 + y//side*17 + frame*37)*3) % 190
                for frame in range(3) for side in (16, 8, 8)
                for y in range(3*side) for x in range(4*side))
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'rawvideo', '-pix_fmt', 'yuv420p',
                    '-s', '64x48', '-i', '-', '-c:v', 'libx264', '-profile:v', 'baseline',
                    '-qp', '24', '-x264-params', 'keyint=1:no-deblock=1:threads=1:analyse=none',
                    path], input=raw, check=True, timeout=10)
    output = folder / 'tiles.yuv'
    subprocess.run(command(path, output), check=True, timeout=10)
    decoded = output.read_bytes()
    if len(decoded) != len(raw) or decoded != reference(path):
        raise AssertionError('Changing macroblock predictions differ from FFmpeg')
    print('Three changing tiled pictures match FFmpeg')


def check_rejections(folder):
    path = folder / 'pcm.mp4'
    original = path.read_bytes()
    packets = subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries',
                                       'packet=size,pos', '-of', 'csv=p=0', path], text=True)
    first, _, last = [list(map(int, row.split(','))) for row in packets.splitlines()]
    size, pos = first
    end = pos + size
    # The final NAL in the generated sample is a single I_PCM slice.
    idr = original.index(b'\x65\x88', pos, end)
    escape = original.index(b'\x00\x00\x03', idr, end)
    damaged = folder / 'bad-avc.mp4'
    dest = folder / 'bad.yuv'
    for i, value in [(idr, 0x61), (idr+1, 0), (escape+3, 4), (end-1, 0),
                     (last[0]+last[1]-1, 0)]:
        data = bytearray(original)
        data[i] = value
        damaged.write_bytes(data)
        result = subprocess.run(command(damaged, dest), capture_output=True, timeout=5)
        if result.returncode != 1 or dest.exists() or result.stdout:
            raise AssertionError(('invalid decode result', i, result.returncode))
    print('Rejected unsupported and damaged slices without leaving named output')


def check_residuals(folder):
    rng = random.Random(42)
    data = bytes(rng.randint(96, 160) for _ in range(384))
    path = folder / 'residuals.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'rawvideo', '-s', '16x16',
                    '-pix_fmt', 'yuv420p', '-i', '-', '-c:v', 'libx264',
                    '-profile:v', 'baseline', '-qp', '24', '-x264-params',
                    'threads=1:keyint=1:no-deblock=1', path], input=data, check=True, timeout=10)
    expected = reference(path)
    actual = subprocess.check_output(command(path), timeout=10)
    if actual != expected or len(set(expected[:16])) < 3:
        raise AssertionError('Nonuniform AC reconstruction differs from FFmpeg')


def check_texture(folder):
    sources = [('testsrc2', 12, 128, 96), ('gradients=seed=42', 24, 128, 96),
               ('smptebars', 36, 128, 96), ('testsrc2', 24, 1920, 1080)]
    for i, (source, qp, w, h) in enumerate(sources):
        path = folder / f'texture-{i}.mp4'
        separator = ':' if '=' in source else '='
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                        f'{source}{separator}s={w}x{h}:r=3:d=1', '-pix_fmt', 'yuv420p',
                        '-c:v', 'libx264', '-profile:v', 'baseline', '-qp', str(qp),
                        '-x264-params', 'threads=1:keyint=1:no-deblock=1', path],
                       check=True, timeout=10)
        actual = subprocess.check_output(command(path), timeout=10)
        if len(actual) != 3 * w * h * 3 // 2 or actual != reference(path):
            raise AssertionError(('intra texture mismatch', source, qp))
    print('Textured pictures, gradients, and color bars match FFmpeg')


def check_quantizers(folder):
    for qp in (1, 6, 12, 18, 24, 32, 40, 51):
        for w, h in ((50, 54), (128, 96), (320, 180)):
            source = random.Random(qp).randbytes(w*h*3)
            path = folder / f'noise-{qp}-{w}.mp4'
            subprocess.run(['ffmpeg', '-v', 'error', '-f', 'rawvideo', '-s', f'{w}x{h}',
                            '-pix_fmt', 'yuv420p', '-i', '-', '-c:v', 'libx264',
                            '-profile:v', 'baseline', '-qp', str(qp), '-x264-params',
                            'threads=1:keyint=1:no-deblock=1', path],
                           input=source, check=True, timeout=10)
            actual = subprocess.check_output(command(path), timeout=10)
            if len(actual) != len(source) or actual != reference(path):
                raise AssertionError(('quantizer mismatch', qp, w, h))
    print('48 noise frames across eight quantizer settings match FFmpeg')


def check_mixed_pcm(folder):
    # One PCM macroblock and three Intra16x16 blocks with no residual.
    # The first two DC tokens use nC=16 from the neighboring PCM block.
    sps = bytes([66, 0xc0, 30]) + pack(ue(0)*2 + ue(2) + ue(1) + '0' + ue(1)*2 + '11001')
    pps = pack(ue(0)*2 + '00' + ue(0)*3 + '000' + ue(0)*3 + '1001')
    header = ue(0) + ue(7) + ue(0) + '0000' + ue(0) + '00' + ue(0) + ue(1)
    mb = ue(3) + ue(0) + ue(0)
    pcm = random.Random(37).randbytes(384)
    tail = (mb + '000011')*2 + mb + '1' + '1'
    slice_data = pack(header + ue(25)) + pcm + pack(tail)
    stream = nal(0x67, sps) + nal(0x68, pps) + nal(0x65, slice_data)
    path = folder / 'mixed-pcm.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'h264', '-i', '-', '-c', 'copy', path],
                   input=stream, check=True, timeout=10)
    actual = subprocess.check_output(command(path), timeout=10)
    if len(actual) != 1536 or actual != reference(path):
        raise AssertionError('Mixed PCM context mismatch')

    # At nC=16, 000010 would signal two trailing ones with only one coefficient.
    data = path.read_bytes()
    offset = data.index(pcm[-16:] + pack(tail)) + 16
    invalid = pack(mb + '000010' + tail[len(mb)+6:])
    damaged = folder / 'invalid-coeff-token.mp4'
    damaged.write_bytes(data[:offset] + invalid + data[offset+len(invalid):])
    dest = folder / 'invalid-coeff-token.yuv'
    result = subprocess.run(command(damaged, dest), capture_output=True, timeout=5)
    if result.returncode != 1 or dest.exists() or result.stdout:
        raise AssertionError('Invalid CAVLC coefficient token was not rejected cleanly')
    print('Mixed PCM prediction matches FFmpeg and invalid CAVLC tokens are rejected')


def check_deblocking(folder):
    for i, (size, options, offsets) in enumerate([
        ('50x54', ['-qp', '24'], '0,0'),
        ('128x96', ['-qp', '38'], '-6,6'),
        ('320x180', ['-qp', '51'], '6,-6'),
        ('1920x1080', ['-crf', '25'], '0,0'),
    ]):
        path = folder / f'filtered-{i}.mp4'
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                        f'testsrc2=s={size}:r=2:d=1', '-pix_fmt', 'yuv420p',
                        '-c:v', 'libx264', '-profile:v', 'baseline', *options,
                        '-x264-params', f'threads=1:keyint=1:deblock={offsets}', path],
                       check=True, timeout=10)
        expected = reference(path)
        unfiltered = reference(path, skip_filter='all')
        if expected == unfiltered or len(expected) != len(unfiltered):
            raise AssertionError(('fixture did not exercise filtering', size, offsets))
        actual = subprocess.check_output(command(path), timeout=10)
        if actual != expected:
            raise AssertionError(('deblocking mismatch', size, offsets))
    print('Filtered IDR pictures match FFmpeg across QP modes and slice offsets')


def filter_fixture(folder, name, control):
    # The first block has QP 0 for filtering. Its neighbors use the slice QP of 44.
    sps = bytes([66, 0xc0, 30]) + pack(ue(0)*2 + ue(2) + ue(1) + '0' + ue(1)*2 + '11001')
    flag = '0' if control is None else '1'
    pps = pack(ue(0)*2 + '00' + ue(0)*3 + '000' + ue(0)*3 + flag + '001')
    header = ue(0) + ue(7) + ue(0) + '0000' + ue(0) + '00' + ue(35)
    prefix = pack(header + (control or '') + ue(25))
    pcm = bytes(124 + (i % 4) for i in range(384))
    mb = ue(3) + ue(0) + ue(0)
    tail = pack((mb + '000011')*2 + mb + '11')
    stream = nal(0x67, sps) + nal(0x68, pps) + nal(0x65, prefix + pcm + tail)
    path = folder / f'control-{name}.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'h264', '-i', '-', '-c', 'copy', path],
                   input=stream, check=True, timeout=10)
    return path, header, prefix


def check_filter_control(folder):
    results = []
    for i, control in enumerate([None, ue(0)+'11', ue(2)+'11', ue(1)]):
        path, _, _ = filter_fixture(folder, i, control)
        raw = subprocess.check_output(command(path), timeout=5)
        if len(raw) != 1536 or raw != reference(path):
            raise AssertionError(('mixed PCM deblocking mismatch', control))
        results.append(raw)
    if results[0] != results[1] or results[1] != results[2] or results[2] == results[3]:
        raise AssertionError('Unexpected filtering across slice control modes')
    print('Implicit and explicit filter controls match FFmpeg on mixed PCM edges')


def check_invalid_filters(folder):
    # Replace equal-length fields in a valid MP4 so packet offsets stay intact.
    valid = ue(0) + ue(11) + ue(12)
    cases = [(ue(2)+'11', ue(3)),
             (valid, ue(0) + ue(13) + ue(12)),
             (valid, ue(0) + ue(11) + ue(14))]
    for i, (control, invalid) in enumerate(cases):
        path, header, prefix = filter_fixture(folder, f'bad-{i}', control)
        data = path.read_bytes()
        at = data.index(b'\x65' + prefix) + 1
        replacement = pack(header + invalid + ue(25))
        assert len(control) == len(invalid) and len(prefix) == len(replacement)
        path.write_bytes(data[:at] + replacement + data[at+len(prefix):])
        dest = folder / 'invalid-filter.yuv'
        result = subprocess.run(command(path, dest), capture_output=True, timeout=5)
        if result.returncode != 1 or dest.exists() or result.stdout:
            raise AssertionError(('invalid filter control accepted', i))
    print('Rejected reserved filter mode and out-of-range alpha and beta offsets')


def check_filter_qps(folder):
    # Signal each slice QP directly, including QP 0 without transform bypass.
    sps = bytes([66, 0xc0, 30]) + pack(ue(0)*2 + ue(2) + ue(1) + '0' + ue(1)*2 + '11001')
    pps = pack(ue(0)*2 + '00' + ue(0)*3 + '000' + ue(0)*3 + '1001')
    stream = nal(0x67, sps) + nal(0x68, pps)
    mb = ue(3) + ue(0) + ue(0)
    # Alternate +1 and -1 DC levels to create horizontal and vertical edges.
    blocks = ''.join(mb + '01' + sign + '1' for sign in '0110')
    for qp in range(52):
        delta = qp - 26
        code = ue(2*abs(delta) - int(delta > 0))
        header = ue(0) + ue(7) + ue(0) + '0000' + ue(qp) + '00' + code + '111'
        stream += nal(0x65, pack(header + blocks + '1'))
    path = folder / 'filter-qps.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'h264', '-i', '-', '-c', 'copy', path],
                   input=stream, check=True, timeout=10)
    actual = subprocess.check_output(command(path), timeout=5)
    expected = reference(path)
    unfiltered = reference(path, skip_filter='all')
    if expected[:16*1536] != unfiltered[:16*1536] or expected == unfiltered:
        raise AssertionError('Unexpected filtering below or above the QP threshold')
    if len(actual) != 52*1536 or actual != expected:
        raise AssertionError('Deblocking mismatch across slice quantizers')
    print('Filtered slices match FFmpeg at all 52 luma quantizers')


def check_skip(folder):
    path = folder / 'skip.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                    'color=orange:s=50x54:r=24:d=2', '-c:v', 'libx264',
                    '-profile:v', 'baseline', '-qp', '24', '-x264-params',
                    'threads=1:ref=1:keyint=20:scenecut=0', path], check=True, timeout=10)
    actual = subprocess.check_output(command(path), timeout=10)
    if len(actual) != 48*50*54*3//2 or actual != reference(path):
        raise AssertionError('P-skip mismatch')
    print('Cropped P-skip pictures match FFmpeg across frame number wrap and IDR resets')


def se(value):
    return ue(2*abs(value) - int(value > 0))


def motion_stream(cols, rows, refs=1, constrained=0, gaps=0):
    sps = bytes([66, 0xc0, 30]) + pack(ue(0)*2 + ue(2) + ue(refs) + str(gaps) +
                                       ue(cols-1) + ue(rows-1) + '11001')
    pps = pack(ue(0)*2 + '00' + ue(0)*3 + '000' + ue(0)*3 + f'1{constrained}01')
    return nal(0x67, sps) + nal(0x68, pps)


def motion_idr(count, seed):
    rng = random.Random(seed)
    header = ue(0) + ue(7) + ue(0) + '0000' + ue(0) + '00' + se(0) + ue(1)
    data = bytearray()
    for _ in range(count):
        data.extend(pack(header + ue(25)))
        data.extend(rng.randbytes(384))
        header = ''
    return nal(0x65, data + b'\x80')


def p_slice(frame, blocks, filtered=False, active=None, changes=None, weights=''):
    header = ue(0) + ue(5) + ue(0) + f'{frame%16:04b}'
    header += '0' if active is None else '1' + ue(active-1)
    header += '0' if changes is None else '1' + changes + ue(3)
    header += weights + '0' + se(0)
    header += '111' if filtered else ue(1)
    return nal(0x41, pack(header + blocks + '1'))


def inter_block(dx, dy, skip=0):
    return ue(skip) + ue(0) + se(dx) + se(dy) + ue(0)


def compare_motion(path, stream, size):
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'h264', '-i', '-', '-c', 'copy', path],
                   input=stream, check=True, timeout=10)
    expected = reference(path)
    actual = subprocess.check_output(command(path), timeout=10)
    if len(actual) != size or actual != expected:
        mismatch = next((i for i, pair in enumerate(zip(actual, expected))
                         if pair[0] != pair[1]), None)
        raise AssertionError(('motion mismatch', path.name, len(actual), mismatch))


def check_constrained_intra(folder):
    # A skipped left neighbor supplies constant samples only when unconstrained.
    header = ue(0)+ue(7)+ue(0)+'0000'+ue(0)+'00'+se(0)+ue(1)
    idr = nal(0x65, pack(header+ue(25))+bytes([42])*384+
              pack(ue(25))+bytes([201])*384+b'\x80')

    def planes(right):
        return b''.join((bytes([42])*side+bytes([right])*side)*side for side in (16, 8, 8))

    for constrained in (0, 1):
        first = motion_stream(2, 1, constrained=constrained)+idr
        expected = planes(201)+planes(128 if constrained else 42)
        for side, block in [(4, ue(5)+'1'*16+ue(0)+ue(3)),
                            (16, ue(8)+ue(0)+se(0)+'1')]:
            stream = first+p_slice(1, ue(1)+block)
            compare_ordered_planes(folder / f'constrained-{constrained}-{side}.mp4',
                                   stream, expected)
    for name, kind, chroma in [('luma', 7, 0), ('chroma', 8, 1)]:
        block = ue(1)+ue(kind)+ue(chroma)+se(0)+'1'
        reject_packet(folder, motion_stream(2, 1, constrained=1)+idr,
                      'constrained horizontal '+name, p_slice(1, block))


def check_constrained_x264(folder):
    for profile, profile_id in [('baseline', 66), ('high', 100)]:
        for slices in (1, 3):
            path = folder / f'constrained-{profile}-{slices}.mp4'
            params = ('threads=1:cabac=0:ref=3:constrained-intra=1:bframes=0:'
                      f'weightp=0:scenecut=0:slices={slices}')
            subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                            'testsrc2=s=256x144:r=16:d=1', '-c:v', 'libx264',
                            '-profile:v', profile, '-x264-params', params, path],
                           check=True, timeout=15)
            trace = subprocess.run(['ffmpeg', '-v', 'info', '-i', path, '-c', 'copy',
                                    '-bsf:v', 'trace_headers', '-f', 'null', '-'],
                                   check=True, text=True, capture_output=True, timeout=15)
            for field, values in [
                    ('profile_idc', {profile_id}), ('entropy_coding_mode_flag', {0}),
                    ('constrained_intra_pred_flag', {1}), ('slice_type', {5, 7}),
                    ('first_mb_in_slice', {0} if slices == 1 else {0, 48, 96})]:
                actual = {int(line.split()[-1]) for line in trace.stderr.splitlines()
                          if f' {field} ' in line}
                if actual != values:
                    raise AssertionError((path.name, field, actual))
            pixels = subprocess.check_output(command(path), timeout=10)
            if len(pixels) != 16*256*144*3//2 or pixels != reference(path):
                raise AssertionError(('constrained intra mismatch', path.name))
    print('Constrained CAVLC prediction matches x264 across profiles and slice boundaries')


def check_motion(folder):
    stream = motion_stream(1, 1)
    for dy in range(-4, 4):
        for dx in range(-4, 4):
            stream += motion_idr(1, 42)
            stream += p_slice(1, inter_block(dx, dy))
    compare_motion(folder / 'phases.mp4', stream, 128*384)
    # Force full-width interior reads as well as edge replication. Four
    # skipped neighbors give the center macroblock a zero MV predictor.
    stream = bytearray(motion_stream(3, 3))
    for dy in range(-4, 4):
        for dx in range(-4, 4):
            stream.extend(motion_idr(9, 17 + dx + 8*dy))
            stream.extend(p_slice(1, inter_block(dx, dy, skip=4) + ue(4)))
    compare_motion(folder / 'interior-phases.mp4', stream, 128*9*384)
    stream = motion_stream(3, 2) + motion_idr(6, 31)
    blocks = ''.join(inter_block(x, y) for x, y in
                     [(8, -4), (2, 1), (-12, 6), (5, 2), (1, -3), (7, 9)])
    stream += p_slice(1, blocks)
    stream += p_slice(2, inter_block(-9, 12, 1) + inter_block(10, -5, 1) + ue(2))
    stream += p_slice(3, ue(6))
    compare_motion(folder / 'vectors.mp4', stream, 4*6*384)
    print('All 64 chroma phases, luma interpolation, vector prediction, and skip runs match FFmpeg')


def check_inter_residuals(folder):
    # Move a textured image by two luma samples per frame and perturb all planes.
    rng = random.Random(123)
    planes = [bytes(rng.randrange(32, 224) for _ in range(w*h))
              for w, h in [(64, 48), (32, 24), (32, 24)]]
    frames = bytearray()
    for frame in range(6):
        for plane, w in zip(planes, (64, 32, 32)):
            shift = frame * (w//32)
            for i in range(len(plane)):
                source = i - min(i%w, shift)
                frames.append(plane[source] + rng.randrange(-8, 9))
    path = folder / 'inter-residuals.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'rawvideo', '-s', '64x48',
                    '-pix_fmt', 'yuv420p', '-i', '-', '-c:v', 'libx264',
                    '-profile:v', 'baseline', '-qp', '18', '-x264-params',
                    'threads=1:ref=1:scenecut=0:partitions=none:no-deblock=1', path],
                   input=frames, check=True, timeout=10)
    actual = subprocess.check_output(command(path), timeout=5)
    types = subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries',
                                     'frame=pict_type', '-of', 'default=nw=1:nk=1', path],
                                    text=True, timeout=5).split()
    if types != ['I'] + ['P']*5:
        raise AssertionError(('unexpected picture types', types))
    if len(actual) != len(frames) or actual != reference(path):
        raise AssertionError('P-frame residual mismatch')
    print('Moving x264 texture with luma and chroma residuals matches FFmpeg')


def reject_packet(folder, first, name, packet, suffix=b''):
    path = folder / 'bad-motion.mp4'
    dest = folder / 'bad-motion.yuv'
    subprocess.run(['ffmpeg', '-v', 'fatal', '-y', '-f', 'h264', '-i', '-',
                    '-c', 'copy', path], input=first+packet+suffix, check=True, timeout=5)
    if packet[4:] not in path.read_bytes():
        raise AssertionError(('missing corrupt sample', name))
    result = subprocess.run(command(path, dest), capture_output=True, timeout=5)
    if result.returncode != 1 or dest.exists() or result.stdout:
        raise AssertionError(('unexpected slice rejection behavior', name))


def check_motion_rejections(folder):
    first = motion_stream(1, 1) + motion_idr(1, 32)
    prefix = ue(0) + ue(0) + se(0) + se(0)
    for name, packet in [
        ('frame gap', p_slice(2, ue(1))),
        ('too many active references', p_slice(1, ue(1), active=17)),
        ('unavailable reference', p_slice(1, ue(0)*2 + '0' + se(0)*2 + ue(0), active=2)),
        ('out-of-range reference', p_slice(1, ue(0)*2 + ue(3) + se(0)*2 + ue(0), active=3)),
        ('missing short-term picture', p_slice(1, ue(1), changes=ue(0)+ue(1))),
        ('long-term reference', p_slice(1, ue(1), changes=ue(2)+ue(0))),
        ('reserved list command', p_slice(1, ue(1), changes=ue(4))),
        ('too many list commands', p_slice(1, ue(1), changes=ue(0)*4)),
        ('oversized frame delta', p_slice(1, ue(1), changes=ue(0)+ue(16))),
        ('skip overflow', p_slice(1, ue(2))),
        ('trailing blocks', p_slice(1, ue(1) + ue(1))),
        ('invalid subpartition', p_slice(1, ue(0) + ue(3) + ue(4))),
        ('missing subpartition vectors', p_slice(1, ue(0) + ue(4) + ue(3)*4)),
        ('truncated partition', p_slice(1, ue(0) + ue(1) + '11')),
        ('truncated vector', p_slice(1, ue(0) + ue(0))),
        ('invalid pattern', p_slice(1, prefix + ue(48))),
        ('invalid QP delta', p_slice(1, prefix + ue(1) + se(26))),
        ('missing residual', p_slice(1, prefix + ue(1) + se(0))),
    ]:
        reject_packet(folder, first, name, packet)
    print('Rejected invalid P-slice references, skip runs, partitions, vectors, and residuals')


def check_mixed_motion(folder):
    base = 'threads=1:scenecut=0'
    cases = [(320, 180, ['-qp', '18'], base + ':ref=1'),
             (1920, 1080, ['-qp', '18'], base + ':ref=1'),
             (1920, 1080, ['-qp', '18'], base + ':ref=3'),
             (384, 216, ['-crf', '23'], base + ':ref=5'),
             (352, 198, ['-crf', '24'], base + ':ref=2:partitions=all')]
    for i, (w, h, rate, settings) in enumerate(cases):
        path = folder / f'mixed-motion-{i}.mp4'
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                        f'testsrc2=s={w}x{h}:r=8:d=1', '-c:v', 'libx264',
                        '-profile:v', 'baseline', *rate, '-x264-params', settings, path],
                       check=True, timeout=10)
        actual = subprocess.check_output(command(path), timeout=10)
        if len(actual) != 8*w*h*3//2 or actual != reference(path):
            raise AssertionError(('mixed intra and motion prediction mismatch', w, h, settings))
    print('Filtered mixed intra and inter prediction matches FFmpeg with fixed QP and CRF')


def check_p_filter(folder):
    for qp, offsets in [(24, '0,0'), (32, '4,-2'), (44, '0,0'), (51, '0,0')]:
        path = folder / f'p-filter-{qp}.mp4'
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                        'testsrc2=s=320x180:r=8:d=1', '-c:v', 'libx264',
                        '-profile:v', 'baseline', '-qp', str(qp), '-x264-params',
                        f'threads=1:ref=1:scenecut=0:partitions=none:deblock={offsets}', path],
                       check=True, timeout=10)
        expected = reference(path)
        # Keep the IDR filtered in both runs to isolate filtering of P pictures.
        skipped = reference(path, skip_filter='nokey')
        size = 320*180*3//2
        if expected[:size] != skipped[:size] or expected == skipped:
            raise AssertionError(('ineffective P filter fixture', qp))
        actual = subprocess.check_output(command(path), timeout=10)
        if len(actual) != 8*size or actual != expected:
            raise AssertionError(('P filter mismatch', qp))
    print('Filtered P pictures match FFmpeg across quantizers and slice offsets')


def check_partitions(folder):
    stream = motion_stream(3, 2) + motion_idr(6, 88)
    rng = random.Random(135)
    for frame in range(1, 5):
        blocks = ''
        for i in range(6):
            kind = 1 + (i+frame)%2
            differences = ''.join(se(rng.randint(-9, 9)) for _ in range(4))
            blocks += ue(0) + ue(kind) + differences + ue(0)
        stream += p_slice(frame, blocks)
    compare_motion(folder / 'partitions.mp4', stream, 5*6*384)
    print('Alternating 16x8 and 8x16 motion partitions match FFmpeg')


def check_subpartitions(folder):
    stream = motion_stream(3, 2) + motion_idr(6, 61)
    rng = random.Random(74)
    for frame in range(1, 5):
        blocks = ''
        for i in range(6):
            # Rotate all four subpartition shapes through each quadrant.
            modes = [(i+frame+k)%4 for k in range(4)]
            blocks += ue(0) + ue(3+(frame+i)%2) + ''.join(map(ue, modes))
            for mode in modes:
                count = (1, 2, 2, 4)[mode]
                blocks += ''.join(se(rng.randint(-12, 12)) for _ in range(2*count))
            blocks += ue(0)
        stream += p_slice(frame, blocks)
    compare_motion(folder / 'subpartitions.mp4', stream, 5*6*384)
    print('P_8x8 and P_8x8ref0 with every subpartition shape match FFmpeg')


def check_vector_threshold(folder):
    # Two 8x16 partitions with no residual. A one-pixel motion difference
    # activates filtering at their common edge, while three quarters do not.
    header = ue(0) + ue(7) + ue(0) + '0000' + ue(0) + '00' + se(0) + ue(1)
    ramp = bytes(32+4*x for side in (16, 8, 8) for _ in range(side) for x in range(side))
    idr = nal(0x65, pack(header + ue(25)) + ramp + b'\x80')
    for dx in (3, 4):
        blocks = ue(0) + ue(2) + se(0)*2 + se(dx) + se(0) + ue(0)
        path = folder / f'threshold-{dx}.mp4'
        stream = motion_stream(1, 1) + idr + p_slice(1, blocks, filtered=True)
        compare_motion(path, stream, 768)
        filtered = reference(path)[384:]
        skipped = reference(path, skip_filter='all')[384:]
        for start, end in [(0, 256), (256, 320), (320, 384)]:
            changed = filtered[start:end] != skipped[start:end]
            if changed != (dx == 4):
                raise AssertionError(('unexpected motion threshold', dx, start))
    print('Motion filtering starts at four quarter samples on all three planes')


def check_adaptive_marking(folder):
    def pcm(frame, level, marking):
        header = ue(0)+ue(7)+ue(0)+f'{frame:04b}'
        header += (ue(0) if frame == 0 else '')+marking+se(0)+ue(1)+ue(25)
        return nal(0x65 if frame == 0 else 0x41, pack(header)+bytes([level])*384+b'\x80')

    def ops(*values):
        return '1'+''.join(map(ue, values))+ue(0)

    def skip(frame, marking='0', long_index=None):
        header = ue(0)+ue(5)+ue(0)+f'{frame:04b}0'
        header += '0' if long_index is None else '1'+ue(2)+ue(long_index)+ue(3)
        return nal(0x41, pack(header+marking+se(0)+ue(1)+ue(1)+'1'))

    first = motion_stream(1, 1, refs=3)+pcm(0, 40, '00')
    # Promote the IDR to long-term index 1 and store picture 2 at index 0.
    pair = first+pcm(1, 80, ops(4, 2, 3, 0, 1))
    full = pair+pcm(2, 120, ops(6, 0))
    # Read the old IDR before removing the other two references, then reset.
    data = full+skip(3, ops(2, 0, 1, 1), 1)+skip(4, ops(5))+skip(1)
    compare_ordered_planes(folder / 'adaptive-marking.mp4', data,
                           b''.join(bytes([v])*384 for v in (40, 80, 120, 40, 40, 40)))
    long_idr = motion_stream(1, 1, refs=2)+pcm(0, 36, '01')
    data = long_idr+pcm(1, 92, '0')+pcm(2, 164, '0')+skip(3, long_index=0)
    compare_ordered_planes(folder / 'long-idr.mp4', data,
                           b''.join(bytes([v])*384 for v in (36, 92, 164, 36)))
    for name, marking in [('unknown command', ops(7)), ('missing short reference', ops(1, 1)),
                          ('missing long reference', ops(2, 0)), ('invalid promotion', ops(3, 0, 0)),
                          ('oversized long list', ops(4, 4)), ('duplicate reset', ops(5, 5)),
                          ('unavailable long index', ops(6, 0))]:
        reject_packet(folder, first, name, skip(1, marking))
    reject_packet(folder, full, 'overfull reference buffer', skip(3, ops()))
    reject_packet(folder, pair, 'unassigned long index', skip(2, long_index=0))
    # A gap changes PicNum distances but supplies no reference pixels.
    gap = motion_stream(1, 1, refs=3, gaps=1)+pcm(0, 42, '00')
    data = gap+p_slice(3, ue(1), changes=ue(0)+ue(2))+skip(4)
    compare_ordered_planes(folder / 'reference-gap.mp4', data, bytes([42])*384*3)
    reject_packet(folder, gap, 'prediction from a missing picture', skip(3))
    reject_packet(folder, gap, 'repeated reference frame number', skip(0))
    reject_packet(folder, gap, 'evicted by gap', p_slice(4, ue(1), changes=ue(0)+ue(3)))
    # Both slices still need the IDR while decoding the picture that drops it.
    def fragment(start, marking):
        header = ue(start)+ue(5)+ue(0)+'000100'+marking+se(0)+ue(1)
        return nal(0x41, pack(header+ue(1)+'1'))

    left = motion_stream(2, 1, refs=2)+motion_idr(2, 53)+fragment(0, ops(1, 0))
    compare_motion(folder / 'marked-slices.mp4', left+fragment(1, ops(1, 0)), 2*768)
    reject_packet(folder, left, 'inconsistent slice marking', fragment(1, ops(4, 1)))
    reject_packet(folder, left, 'missing slice marking', fragment(1, '0'))
    print('Adaptive marking, long-term list selection, sliding eviction, and resets match FFmpeg')


def check_reference_window(folder):
    stream = motion_stream(1, 1, refs=3)
    for seed in (24, 53):
        stream += motion_idr(1, seed)
        for frame in range(1, 20):
            blocks = ue(1) if frame%4 in (1, 2) else inter_block(1, -1)
            stream += p_slice(frame, blocks)
    compare_motion(folder / 'reference-window.mp4', stream, 40*384)
    print('Short-term reference window matches FFmpeg across skips, wraparound, and IDR resets')


def check_multi(folder):
    stream = motion_stream(3, 2, refs=4) + motion_idr(6, 143)
    rng = random.Random(9)
    for frame in range(1, 22):
        active = min(frame, 4)
        blocks = ''
        for i in range(6):
            kind = (frame+i)%5
            blocks += ue(0) + ue(kind)
            modes = [3, 0, 1, 2] if kind >= 3 else [0]*(1 if kind == 0 else 2)
            if kind >= 3:
                blocks += ''.join(map(ue, modes))
            if active > 1 and kind != 4:
                for k in range(len(modes)):
                    index = (frame+i+k)%active
                    blocks += str(1-index) if active == 2 else ue(index)
            for mode in modes:
                blocks += ''.join(se(rng.randint(-8, 8)) for _ in range((2, 4, 4, 8)[mode]))
            blocks += ue(0)
        stream += p_slice(frame, blocks, filtered=True, active=active)
    compare_motion(folder / 'avc-multi-reference.mp4', stream, 22*6*384)
    print('Per-partition reference selection matches FFmpeg across four pictures and frame wrap')


def check_reordering(folder):
    stream = motion_stream(1, 1, refs=3) + motion_idr(1, 72)
    for frame in range(1, 16):
        stream += p_slice(frame, inter_block(2, -1))
    # At frame_num 0, select frame 13 instead of 15 for the all-skip picture.
    stream += p_slice(16, ue(1), changes=ue(0)+ue(2))
    # Subtract three and add one to put frames 14 and 15 first, then select 15.
    changes = ue(0) + ue(2) + ue(1) + ue(0)
    blocks = ue(0) + ue(0) + ue(1) + se(0)*2 + ue(0)
    stream += p_slice(17, blocks, active=3, changes=changes)
    stream += p_slice(18, ue(1))
    path = folder / 'reorder.mp4'
    compare_motion(path, stream, 19*384)
    data = subprocess.check_output(command(path), timeout=5)
    frames = [data[i:i+384] for i in range(0, len(data), 384)]
    if frames[13] == frames[15] or frames[16:] != [frames[13], frames[15], frames[15]]:
        raise AssertionError('Incorrect reference list after reordering')
    print('Short-term list changes and reordered skip pictures match FFmpeg across wrap')


def check_reference_limit(folder):
    stream = motion_stream(1, 1, refs=16) + motion_idr(1, 41)
    for frame in range(1, 16):
        stream += p_slice(frame, inter_block(3, -2))
    oldest = ue(0)*2 + ue(15) + se(0)*2 + ue(0)
    stream += p_slice(16, ue(1), changes=ue(0)+ue(15))
    for frame in range(17, 33):
        stream += p_slice(frame, oldest, active=16)
    path = folder / 'sixteen-references.mp4'
    compare_motion(path, stream, 33*384)
    raw = reference(path)
    if raw[:17*384] != raw[16*384:]:
        raise AssertionError('The oldest picture did not cycle through all 16 slots')
    print('All 16 reference slots survive sliding-window eviction and two frame number wraps')


def check_shared_reference_filter(folder):
    # A skipped frame shares its pixels with the IDR but has a distinct PicNum.
    # Equal vectors across different pictures still require boundary strength 1.
    header = ue(0) + ue(7) + ue(0) + '0000' + ue(0) + '00' + se(0) + ue(1)
    ramp = bytes(32+4*x for side in (16, 8, 8) for _ in range(side) for x in range(side))
    stream = motion_stream(1, 1, refs=2) + nal(0x65, pack(header + ue(25)) + ramp + b'\x80')
    stream += p_slice(1, ue(1))
    blocks = ue(0) + ue(2) + '10' + se(0)*4 + ue(0)
    stream += p_slice(2, blocks, filtered=True, active=2)
    path = folder / 'shared-reference.mp4'
    compare_motion(path, stream, 3*384)
    if reference(path) == reference(path, skip_filter='all'):
        raise AssertionError('Reference switch did not activate filtering')
    print('Deblocking distinguishes equal motion vectors on pictures sharing pixel data')


def check_cabac(folder):
    cases = [('color=orange', 16, 16, 12), ('color=blue', 128, 96, 24),
             ('testsrc2', 50, 54, 6), ('gradients=seed=42', 128, 96, 32),
             ('testsrc2', 320, 180, 51), ('testsrc2', 1920, 1080, 24)]
    for i, (source, w, h, qp) in enumerate(cases):
        path = folder / f'cabac-{i}.mp4'
        separator = ':' if '=' in source else '='
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                        f'{source}{separator}s={w}x{h}:r=3:d=1', '-pix_fmt', 'yuv420p',
                        '-c:v', 'libx264', '-profile:v', 'main', '-qp', str(qp),
                        '-x264-params', 'threads=1:keyint=1:cabac=1', path],
                       check=True, timeout=10)
        data = path.read_bytes()
        config = data.index(b'avcC') + 4
        pps = config + 6 + 2 + int.from_bytes(data[config+6:config+8], 'big')
        # x264 writes SPS and PPS IDs of zero, then entropy_coding_mode_flag.
        if data[config+1] != 77 or data[pps+4] & 0xe0 != 0xe0:
            raise AssertionError('Expected a Main profile CABAC fixture')
        actual = subprocess.check_output(command(path), timeout=10)
        if len(actual) != 3*w*h*3//2 or actual != reference(path):
            raise AssertionError(('CABAC reconstruction mismatch', source, qp))
    print('Main profile CABAC IDR pictures match FFmpeg')


def check_cabac_rejections(folder):
    # Fixed x264 16x16 orange IDR at QP 12 with byte-aligned arithmetic data.
    sets = bytes.fromhex('00000001674d400addec044000000300400000030183c489e0'
                         '0000000168ee03b2c8')
    header = bytes.fromhex('000000016588843a')
    body = bytes.fromhex('fee3abf814cdea29d0fe58137e60c1')
    compare_motion(folder / 'cabac-control.mp4', sets + header + body, 384)
    dest = folder / 'bad-cabac.yuv'
    for name, packet in [
        ('offset-510', header + b'\xff\x00' + body[2:]),
        ('offset-511', header + b'\xff\x80' + body[2:]),
        ('truncated', header + body[:-2]),
        ('trailing', header + body + b'\x01\x01'),
        ('alignment', bytes.fromhex('000000016588820ebe') + body),
    ]:
        path = folder / f'bad-cabac-{name}.mp4'
        subprocess.run(['ffmpeg', '-v', 'fatal', '-f', 'h264', '-i', '-', '-c', 'copy', path],
                       input=sets+header+body+packet, check=True, timeout=5)
        if packet[4:] not in path.read_bytes():
            raise AssertionError(('missing malformed CABAC packet', name))
        result = subprocess.run(command(path, dest), capture_output=True, timeout=5)
        if result.returncode != 1 or dest.exists() or result.stdout:
            raise AssertionError(('invalid CABAC accepted', name))
    print('Rejected invalid CABAC alignment, offsets, truncation, and trailing data')


def check_cabac_skip(folder):
    for init in range(3):
        path = folder / f'cabac-skip-{init}.mp4'
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                        'color=orange:s=50x54:r=24:d=1', '-c:v', 'libx264',
                        '-profile:v', 'main', '-qp', '24', '-x264-params',
                        'threads=1:ref=1:keyint=20:scenecut=0:bframes=0:weightp=0:'
                        f'cabac=1:cabac-idc={init}', path], check=True, timeout=10)
        trace = subprocess.run(['ffmpeg', '-v', 'info', '-i', path, '-c', 'copy',
                                '-bsf:v', 'trace_headers', '-f', 'null', '-'],
                               check=True, capture_output=True, text=True, timeout=10)
        values = [int(line.split()[-1]) for line in trace.stderr.splitlines()
                  if 'cabac_init_idc' in line]
        if values != [init]*22:
            raise AssertionError(('unexpected CABAC P-slice initialization', init, values))
        actual = subprocess.check_output(command(path), timeout=10)
        if len(actual) != 24*50*54*3//2 or actual != reference(path):
            raise AssertionError(('CABAC skip mismatch', init))
    print('CABAC P-skip matches FFmpeg for all three initialization modes')


def check_cabac_texture(folder):
    rng = random.Random(115)
    pixels = bytes(rng.randrange(72, 184) for _ in range(50*54*3))
    for qp in (12, 24, 36, 48):
        path = folder / f'cabac-noise-{qp}.mp4'
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'rawvideo', '-s', '50x54',
                        '-pix_fmt', 'yuv420p', '-i', '-', '-c:v', 'libx264',
                        '-profile:v', 'main', '-qp', str(qp), '-x264-params',
                        'threads=1:keyint=1:cabac=1:no-deblock=1', path],
                       input=pixels, check=True, timeout=10)
        actual = subprocess.check_output(command(path), timeout=10)
        if len(actual) != len(pixels) or actual != reference(path):
            raise AssertionError(('CABAC noise mismatch', qp))
    print('Cropped CABAC noise with filtering disabled matches FFmpeg')


def check_cabac_inter(folder):
    for init in range(3):
        for refs in (1, 3):
            path = folder / f'cabac-moving-{init}-{refs}.mp4'
            subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                            'testsrc2=s=320x180:r=8:d=1', '-c:v', 'libx264',
                            '-profile:v', 'main', '-qp', '24', '-x264-params',
                            f'threads=1:ref={refs}:scenecut=0:bframes=0:weightp=0:'
                            f'cabac=1:cabac-idc={init}', path], check=True, timeout=10)
            frames = reference(path)
            size = 320*180*3//2
            types = subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries',
                                             'frame=pict_type', '-of', 'default=nw=1:nk=1', path],
                                            text=True, timeout=5).split()
            if types != ['I'] + ['P']*7 or len(frames) != 8*size or frames[:size] == frames[size:2*size]:
                raise AssertionError('Expected moving CABAC P pictures')
            if subprocess.check_output(command(path), timeout=10) != frames:
                raise AssertionError(('CABAC P mismatch', init, refs))
    print('Coded CABAC P pictures match FFmpeg across initialization modes and reference counts')


def check_weights(folder):
    # Main profile CAVLC with explicit weights and a single short-term reference.
    sps = bytes([77, 0x40, 30]) + pack(ue(0)*2 + ue(2) + ue(1) + '0' + ue(0)*2 + '11001')
    pps = pack(ue(0)*2 + '00' + ue(0)*3 + '100' + ue(0)*3 + '1001')
    first = nal(0x67, sps) + nal(0x68, pps) + motion_idr(1, 105)
    weights = ue(0) + ue(1) + '1' + se(-1) + se(127) + '1' + se(3) + se(11) + se(1) + se(-5)
    stream = first + p_slice(1, ue(1), weights=weights)
    stream += p_slice(2, ue(1), weights=ue(7)*2 + '00')
    stream += p_slice(3, inter_block(-3, 7), weights=weights)
    path = folder / 'weighted-skip.mp4'
    compare_motion(path, stream, 4*384)
    data = subprocess.check_output(command(path), timeout=5)
    expected = bytes(max(0, 127-v) for v in data[:256])
    expected += bytes(min(255, (3*v+1)//2+11) for v in data[256:320])
    expected += bytes(max(0, (v+1)//2-5) for v in data[320:384])
    if data[384:1152] != expected*2:
        raise AssertionError('Unexpected weighted skip or default weights')
    for name, invalid in [('luma denominator', ue(8)+ue(0)+'00'),
                          ('chroma denominator', ue(0)+ue(8)+'00'),
                          ('luma scale', ue(0)*2+'1'+se(128)+se(0)+'0'),
                          ('chroma offset', ue(0)*2+'01'+se(1)+se(-129)+se(1)+se(0))]:
        reject_packet(folder, first, name, p_slice(1, ue(1), weights=invalid))
    print('Weighted skip, clipping, rounding, and fractional motion match FFmpeg')


def check_multiple_pps(folder):
    # PPS 1 omits the deblocking controls carried by PPS 0.
    def extra(control=0):
        return nal(0x68, pack(ue(1)+ue(0)+'00'+ue(0)*3+'000'+ue(0)*3+f'{control}001'))

    def skip(frame, pps, control):
        header = ue(0)+ue(5)+ue(pps)+f'{frame:04b}000'+se(0)
        return nal(0x41, pack(header+(ue(1) if control else '')+ue(1)+'1'))

    start = motion_stream(1, 1)+extra()+motion_idr(1, 19)
    stream = start+skip(1, 1, False)+skip(2, 0, True)
    # Replace an inactive set without changing the current picture's selection.
    stream += extra(1)+skip(3, 0, True)+skip(4, 1, True)
    path = folder / 'multiple-pps.mp4'
    compare_motion(path, stream, 5*384)
    pixels = reference(path)
    if pixels != pixels[:384]*5:
        raise AssertionError('PPS switches changed skipped reference pixels')
    reject_packet(folder, start, 'unknown PPS ID', skip(1, 2, True))


def check_poc_cycle(folder):
    # Type 1 with inferred zero deltas and a two-entry offset cycle.
    cycle = ue(1) + '1' + se(-1) + se(0) + ue(2) + se(2) + se(2)
    sps = bytes([66, 0xc0, 30]) + pack(ue(0)*2 + cycle + ue(2) + '0' + ue(0)*2 + '11001')
    pps = pack(ue(0)*2 + '00' + ue(0)*3 + '000' + ue(0)*3 + '1001')
    first = nal(0x67, sps) + nal(0x68, pps) + motion_idr(1, 64)
    stream = first + p_slice(1, inter_block(4, 0))
    # Select the IDR through an updated default reference count, then restore
    # the original PPS and decode a block without an explicit reference index.
    updated = pack(ue(0)*2 + '00' + ue(0) + ue(1) + ue(0) + '000' + ue(0)*3 + '1001')
    stream += nal(0x68, updated) + p_slice(2, ue(0)*2 + '0' + se(0)*2 + ue(0))
    stream += nal(0x68, pps) + p_slice(3, inter_block(0, 0))
    path = folder / 'poc-cycle.mp4'
    compare_motion(path, stream, 4*384)
    frames = reference(path)
    if frames[:384] == frames[384:768] or frames[768:] != frames[:384]*2:
        raise AssertionError('PPS update lost the IDR reference')
    print('Type 1 POC and midstream PPS replacement preserve reference pictures')


def check_weighted_fade(folder):
    path = folder / 'weighted-fade.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                    'testsrc2=s=320x180:r=16:d=1,fade=t=in:st=0:d=0.8',
                    '-c:v', 'libx264', '-profile:v', 'main', '-crf', '23',
                    '-x264-params', 'threads=1:ref=3:scenecut=0:bframes=0:weightp=2:cabac=1',
                    path], check=True, timeout=10)
    trace = subprocess.run(['ffmpeg', '-v', 'info', '-i', path, '-c', 'copy',
                            '-bsf:v', 'trace_headers', '-f', 'null', '-'],
                           check=True, capture_output=True, text=True, timeout=10)
    if not any('luma_weight_l0_flag' in line and line.endswith(' = 1')
               for line in trace.stderr.splitlines()):
        raise AssertionError('Fade fixture did not signal explicit luma weights')
    data = subprocess.check_output(command(path), timeout=10)
    if len(data) != 16*320*180*3//2 or data != reference(path):
        raise AssertionError('Weighted CABAC fade mismatch')
    print('Weighted CABAC fade matches FFmpeg across 16 pictures')


def check_slices(folder):
    # 12 macroblocks per row, seven coded rows including bottom padding.
    for i, settings in enumerate(['slices=4', 'slice-max-mbs=17',
                                  'slice-max-mbs=9:no-deblock=1', 'slice-max-mbs=1']):
        for cabac in (0, 1):
            path = folder / f'slices-{i}-{cabac}.mp4'
            subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                            'testsrc2=s=192x108:r=8:d=1', '-c:v', 'libx264',
                            '-profile:v', 'main', '-crf', '22', '-x264-params',
                            f'threads=1:bframes=0:ref=3:scenecut=0:weightp=0:cabac={cabac}:{settings}',
                            path], check=True, timeout=15)
            trace = subprocess.run(['ffmpeg', '-v', 'info', '-i', path, '-c', 'copy',
                                    '-bsf:v', 'trace_headers', '-f', 'null', '-'],
                                   check=True, capture_output=True, text=True, timeout=15)
            starts = [int(line.split()[-1]) for line in trace.stderr.splitlines()
                      if 'first_mb_in_slice' in line]
            if starts.count(0) != 8 or len(starts) < 8*4 or (i and not any(x%12 for x in starts)):
                raise AssertionError(('unexpected slice layout', settings))
            actual = subprocess.check_output(command(path), timeout=10)
            if len(actual) != 8*192*108*3//2 or actual != reference(path):
                raise AssertionError(('slice mismatch', settings, cabac))
    print('CAVLC and CABAC multi-slice I/P pictures match FFmpeg down to one block per slice')


def intra_fragment(first, sign, control, qp=36, picture=0):
    # One Intra16x16 block with a single signed DC level in each IDR slice.
    header = ue(first) + ue(7) + ue(0) + '0000' + ue(picture) + '00' + se(qp-26)
    header += ue(control) + ('' if control == 1 else se(0)*2)
    return nal(0x65, pack(header + ue(3) + ue(0) + se(0) + '01' + sign + '11'))


def check_slice_filter(folder):
    results = []
    for control in (0, 1, 2):
        stream = motion_stream(2, 1) + intra_fragment(0, '0', control)
        stream += intra_fragment(1, '1', control, qp=34)
        path = folder / f'slice-filter-{control}.mp4'
        compare_motion(path, stream, 768)
        results.append(reference(path))
    if results[0] == results[1] or results[1] != results[2]:
        raise AssertionError('Expected only mode 0 to smooth the inter-slice edge')
    print('Slice QP changes and all three filter boundary modes match FFmpeg')


def check_invalid_slices(folder):
    slices = [intra_fragment(i, '0', 1) for i in range(4)]
    path = folder / 'four-slices.mp4'
    compare_motion(path, motion_stream(2, 2) + b''.join(slices), 4*384)
    original = path.read_bytes()
    damaged = folder / 'invalid-slices.mp4'
    dest = folder / 'invalid-slices.yuv'
    # Patch only the NAL payload. This keeps sample lengths and offsets intact.
    for name, index, replacement in [
        ('duplicate start', 2, slices[1]),
        ('missing macroblock', 1, slices[2]),
        ('descending start', 3, slices[1]),
        ('past end', 3, intra_fragment(4, '0', 1)),
        ('different IDR', 2, intra_fragment(2, '0', 1, picture=1)),
        ('missing stop bit', 3, slices[3][:-1] + b'\x00'),
    ]:
        target = slices[index][4:]
        if len(replacement[4:]) != len(target) or original.count(target) != 1:
            raise AssertionError(('invalid slice fixture', name))
        damaged.write_bytes(original.replace(target, replacement[4:]))
        result = subprocess.run(command(damaged, dest), capture_output=True, timeout=5)
        if result.returncode != 1 or dest.exists() or result.stdout:
            raise AssertionError(('bad slice accepted', name))
        pipe = subprocess.run(command(damaged), capture_output=True, timeout=5)
        if pipe.returncode != 1 or pipe.stdout:
            raise AssertionError(('partial picture emitted', name))
    print('Rejected malformed slice layouts and incomplete pictures without output')


def check_b_frames(folder, direct, cabac):
    for size, run, refs, frames in [('128x96', 1, 1, 48), ('320x180', 2, 3, 48),
                                    ('50x54', 3, 2, 48), ('1920x1080', 2, 3, 8)]:
        path = folder / f'{direct}-{cabac}-{size}.mp4'
        params = (f'threads=1:ref={refs}:bframes={run}:b-pyramid=none:b-adapt=0:'
                  f'direct={direct}:weightb=0:weightp=0:scenecut=0:cabac={cabac}:cabac-idc={run-1}')
        if run == 2:
            params += ':keyint=16'
        if run == 3:
            params += ':slice-max-mbs=7'
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                        f'testsrc2=s={size}:r={frames}:d=1', '-c:v', 'libx264',
                        '-profile:v', 'main', '-crf', '23', '-x264-params', params, path],
                       check=True, timeout=15)
        types = subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries',
                                         'frame=pict_type', '-of', 'default=nw=1:nk=1', path],
                                        text=True, timeout=10).split()
        if len(types) != frames or 'B'*run not in ''.join(types) or (frames == 48 and
                run == 2 and types.count('I') != 3):
            raise AssertionError(('unexpected x264 picture types', size, types))
        if frames == 48:
            check_b_headers(path, direct, cabac, run)
        width, height = map(int, size.split('x'))
        actual = subprocess.check_output(command(path), timeout=20)
        if len(actual) != width*height*3//2*frames or actual != reference(path):
            raise AssertionError(('B picture mismatch', direct, cabac, size, run, refs))
        if run == 3 and direct == 'temporal':
            check_bad_b_slices(path, actual[:width*height*3//2])
    entropy = 'CABAC' if cabac else 'CAVLC'
    print(f'{entropy} {direct} B pictures match FFmpeg across cropping, IDR boundaries, and consecutive B runs')


def check_baseline_display_order(folder):
    # Two reference slots force eviction before output. Frame numbers and
    # type 0 POC values both wrap at 16. Type 1 uses a signed two-step cycle.
    pps = nal(0x68, pack(ue(0)*2+'01'+ue(0)*3+'000'+se(0)*3+'1001'))
    for kind in (0, 1):
        cycle = ue(0)*2 if kind == 0 else ue(1)+'0'+se(0)+se(-2)+ue(2)+se(3)+se(-1)
        sps = bytes([66, 0x80, 30])+pack(ue(0)*2+cycle+ue(2)+'0'+ue(0)*2+'11001')
        prefix = nal(0x67, sps)+pps

        def picture(frame, poc, bad=False):
            header = ue(0)+ue(7)+ue(0)+f'{frame%16:04b}'
            if frame == 0:
                header += ue(0)
            if kind == 0:
                header += f'{poc%16:04b}'+se(int(bad))
            else:
                expected = frame+2*(frame%2)
                header += se(poc-expected)+se(2+int(bad))
            header += ('00' if frame == 0 else '0')+se(0)+ue(1)+ue(25)
            return nal(0x65 if frame == 0 else 0x41, pack(header)+bytes([30+poc])*384+b'\x80')

        order = [0]+[poc for n in range(1, 19, 2) for poc in (n+1, n)]
        stream = prefix+b''.join(picture(i, poc) for i, poc in enumerate(order))
        expected = b''.join(bytes([30+i])*384 for i in range(19))
        compare_ordered_planes(folder / f'baseline-order-{kind}.mp4', stream, expected)
        first = prefix+picture(0, 0)
        reject_packet(folder, first, 'unequal progressive field order', picture(1, 1, bad=True))
        reject_packet(folder, first, 'duplicate display order', picture(1, 0))
        if kind == 0:
            # Non-reference pictures straddle a wrap and must leave both
            # the frame number and the latest reference POC unchanged.
            def skip(poc, delta=0):
                header = ue(0)+ue(5)+ue(0)+f'0011{poc%16:04b}'+se(delta)+('01'+ue(0)+ue(1)+ue(3) if poc == 12 else '00')
                return nal(1, pack(header+se(0)+ue(1)+ue(1)+'1'))

            data = first+picture(1, 8)+picture(2, 16)
            stream = data+skip(12)+skip(18)+picture(3, 20)
            compare_ordered_planes(folder / 'baseline-queued-p.mp4', stream,
                                   b''.join(bytes([v])*384 for v in (30, 38, 38, 46, 46, 50)))
            reject_packet(folder, data, 'non-reference field delta', skip(12, 1))
            reject_packet(folder, data, 'non-reference duplicate POC', skip(16))



def check_baseline_non_reference(folder):
    # In decode order, only the I pictures advance frame_num and enter the DPB.
    sps = bytes([66, 0x80, 30])+pack(ue(0)*4+ue(2)+'0'+ue(0)*2+'11001')
    pps = pack(ue(0)*2+'00'+ue(0)*3+'000'+se(0)*3+'1001')
    stream = nal(0x67, sps)+nal(0x68, pps)

    def anchor(frame, poc, level):
        header = ue(0)+ue(7)+ue(0)+f'{frame:04b}'
        header += ue(0)+'000000' if frame == 0 else f'{poc:04b}0'
        return nal(0x65 if frame == 0 else 0x61, pack(header+se(0)+ue(1)+ue(25))
                   + bytes([level])*384 + b'\x80')

    def skip(poc, frame=3, refs='00'):
        header = ue(0)+ue(5)+ue(0)+f'{frame:04b}{poc:04b}'+refs
        return nal(1, pack(header+se(0)+ue(1)+ue(1)+'1'))

    stream += anchor(0, 0, 40)+anchor(1, 6, 90)+anchor(2, 12, 155)
    # Select the older reference, then use the default list across a POC wrap.
    older = skip(14, refs='01'+ue(0)+ue(1)+ue(3))
    data = stream+older+skip(0, refs='1'+ue(1)+'0')+anchor(3, 2, 201)+skip(4, 4)
    compare_ordered_planes(folder / 'baseline-nonref.mp4', data,
                           b''.join(bytes([v])*384 for v in (40, 90, 155, 90, 155, 201, 201)))
    for name, packet in [
            ('duplicate POC', skip(14)), ('backward POC', skip(13)),
            ('frame gap', skip(0, 4)), ('unavailable reference', skip(0, refs='1'+ue(2)+'0')),
            ('out-of-order anchor', anchor(3, 13, 201))]:
        reject_packet(folder, stream+older, 'Baseline non-reference P '+name, packet)


def check_hierarchical_b(folder):
    # The reference B at POC 4 must supply opposite lists for POCs 2 and 6.
    sps = bytes([77, 0x40, 30])+pack(ue(0)*4+ue(4)+'0'+ue(0)*2+'11001')
    pps = pack(ue(0)*2+'01'+ue(0)*3+'000'+ue(0)*3+'1001')
    prefix = nal(0x67, sps)+nal(0x68, pps)

    def anchor(frame, poc, level):
        header = ue(0)+ue(7)+ue(0)+f'{frame:04b}'
        header += (ue(0) if frame == 0 else '')+f'{poc:04b}'+se(0)
        header += ('00' if frame == 0 else '0')+se(0)+ue(1)+ue(25)
        return nal(0x65 if frame == 0 else 0x41, pack(header)+bytes([level])*384+b'\x80')

    def direct(frame, poc, reference=False, lists='00', spatial=1):
        header = ue(0)+ue(6)+ue(0)+f'{frame:04b}{poc:04b}'+se(0)+f'{spatial}0'+lists
        header += ('0' if reference else '')+se(0)+ue(1)
        return nal(0x21 if reference else 1, pack(header+ue(1)+'1'))

    anchors = prefix+anchor(0, 0, 40)+anchor(1, 8, 200)
    middle = anchors+direct(2, 4, reference=True)
    data = middle+direct(3, 2)+direct(3, 6)
    compare_ordered_planes(folder / 'hierarchical-b.mp4', data,
                           b''.join(bytes([v])*384 for v in (40, 80, 120, 160, 200)))
    # Select the original anchors instead of the nearest reference B.
    def select(distance):
        return '1'+ue(0)+ue(distance-1)+ue(3)

    data = middle+direct(3, 2, lists='0'+select(2))+direct(3, 6, lists=select(3)+'0')
    compare_ordered_planes(folder / 'hierarchical-lists.mp4', data,
                           b''.join(bytes([v])*384 for v in (40, 120, 120, 120, 200)))
    for name, packet in [
            ('unavailable list entry', direct(3, 2, lists=select(4)+'0')),
            ('duplicate reference POC', direct(3, 4)),
            ('invalid frame number', direct(4, 2)),
            ('unsupported temporal hierarchy', direct(3, 2, spatial=0))]:
        reject_packet(folder, middle, name, packet)


def check_b_order(folder):
    # Two constant PCM anchors make each reference list and rounding observable.
    sps = bytes([77, 0x40, 30]) + pack(ue(0)*4 + ue(2) + '0' + ue(0)*2 + '11001')
    def pps(mode, weighted=0):
        return nal(0x68, pack(ue(0)*2 + '00' + ue(0)*3 + f'{weighted}{mode:02b}' + ue(0)*3 + '1001'))

    first = nal(0x67, sps) + pps(0)
    first += nal(0x65, pack(ue(0)+ue(7)+ue(0)+'0000'+ue(0)+'000000'+se(0)+ue(1)+ue(25))
                 + bytes([40])*384 + b'\x80')
    def anchors(poc):
        header = ue(0)+ue(7)+ue(0)+f'0001{poc:04b}0'+se(0)+ue(1)+ue(25)
        return first + nal(0x61, pack(header) + bytes([201])*384 + b'\x80')

    def b_slice(poc, block, flags='1000', frame=2):
        header = ue(0)+ue(6)+ue(0)+f'{frame:04b}{poc:04b}'+flags+se(0)+ue(1)
        return nal(1, pack(header+block+'1'))

    stream = anchors(8) + b_slice(1, ue(1))
    for mode in (1, 2, 3):
        stream += b_slice(mode*2, ue(0)+ue(mode)+se(0)*(4 if mode == 3 else 2)+ue(0))
    # P-skip must still select the second anchor after all four non-reference pictures.
    stream += nal(0x41, pack(ue(0)+ue(5)+ue(0)+'00101010000'+se(0)+ue(1)+ue(1)+'1'))
    path = folder / 'b-order.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'h264', '-i', '-', '-c', 'copy', path],
                   input=stream, check=True, timeout=10)
    expected = b''.join(bytes([level])*384 for level in (40, 121, 40, 201, 121, 201, 201))
    def decode_annex_b(data):
        return subprocess.check_output(['ffmpeg', '-v', 'error', '-xerror', '-f', 'h264',
                                        '-i', '-', '-fps_mode', 'passthrough', '-f', 'rawvideo', '-'],
                                       input=data, timeout=10)

    decoded = decode_annex_b(stream)
    if decoded != expected or subprocess.check_output(command(path), timeout=10) != expected:
        raise AssertionError(('B display order or prediction mismatch', decoded[::384]))
    # Switch only weighted_bipred_idc. The skipped B at POC 1 and Bi
    # block at POC 6 get list 1 weights 8/64 and 48/64 respectively.
    weighted_stream = stream.replace(pps(0), pps(2), 1)
    weighted = folder / 'b-implicit.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'h264', '-i', '-', '-c', 'copy', weighted],
                   input=weighted_stream, check=True, timeout=10)
    expected = b''.join(bytes([level])*384 for level in (40, 60, 40, 201, 161, 201, 201))
    if (decode_annex_b(weighted_stream) != expected or
            subprocess.check_output(command(weighted), timeout=10) != expected):
        raise AssertionError('Implicit B weights changed single-list predictions or rounded incorrectly')
    # Different denominators, an inferred list 1 luma weight, signed
    # offsets, and clipping distinguish single-list prediction from blending.
    table = ue(1)+ue(2)+'1'+se(-1)+se(5)+'1'+se(2)+se(-5)+se(6)+se(3)
    table += '01'+se(6)+se(2)+se(-2)+se(-2)
    explicit = anchors(8).replace(pps(0), pps(1), 1)
    data = explicit+b_slice(1, ue(1), '1000'+table)
    for mode in (1, 2, 3):
        block = ue(0)+ue(mode)+se(0)*(4 if mode == 3 else 2)+ue(0)
        data += b_slice(mode*2, block, '1000'+table)

    def planes(y, u, v):
        return bytes([y])*256+bytes([u])*64+bytes([v])*64

    blend = planes(94, 160, 0)
    expected = bytes([40])*384+blend+planes(0, 15, 63)+planes(201, 255, 0)+blend+bytes([201])*384
    compare_ordered_planes(folder / 'b-explicit.mp4', data, expected)
    for name, bad in [('denominator', ue(8)+ue(0)+'0000'),
                      ('scale', ue(0)*2+'1'+se(128)+se(0)+'000'),
                      ('offset', ue(0)*2+'001'+se(1)+se(-129)+'0')]:
        reject_packet(folder, explicit, 'explicit B '+name, b_slice(1, ue(1), '1000'+bad))

    # Two non-reference P pictures precede their IDR across the POC wrap.
    def leading(poc, level):
        header = ue(0)+ue(5)+ue(0)+f'0001{poc:04b}00'
        weights = ue(0)*2+'1'+se(1)+se(level-40)+'1'+(se(1)+se(level-40))*2
        return nal(1, pack(header+weights+se(0)+ue(1)+ue(1)+'1'))

    leading_anchor = first.replace(pps(0), pps(0, 1), 1)
    data = leading_anchor+leading(12, 12)+leading(14, 24)
    compare_ordered_planes(folder / 'leading-p.mp4', data,
                           b''.join(bytes([v])*384 for v in (12, 24, 40)))
    reject_packet(folder, data, 'duplicate leading POC', leading(14, 30))
    reject_packet(folder, leading_anchor, 'leading P after IDR', leading(2, 30))
    reject_packet(folder, anchors(8).replace(pps(0), pps(1), 1),
                  'explicit B weights without a table', b_slice(1, ue(1)))
    for name, packet in [
            ('duplicate POC', b_slice(2, ue(1))+b_slice(2, ue(1))),
            ('decreasing POC', b_slice(4, ue(1))+b_slice(2, ue(1))),
            ('outside anchors', b_slice(9, ue(1))),
            ('wrong frame number', b_slice(2, ue(1), frame=3)),
            ('list modification', b_slice(2, ue(1), flags='1010')),
            ('oversized skip run', b_slice(2, ue(2))),
            ('invalid macroblock', b_slice(2, ue(0)+ue(49)))]:
        split = packet.rindex(b'\x00\x00\x00\x01')
        reject_packet(folder, anchors(8)+packet[:split], name, packet[split:])
    reject_packet(folder, anchors(9), 'backward anchor interval', b_slice(7, ue(1)))
    print('B prediction, display order, reference retention, and rejection checks passed')


def check_b_headers(path, direct, cabac, run):
    trace = subprocess.run(['ffmpeg', '-v', 'info', '-i', path, '-c', 'copy',
                            '-bsf:v', 'trace_headers', '-f', 'null', '-'],
                           check=True, capture_output=True, text=True, timeout=15)
    lines = trace.stderr.splitlines()

    def values(field):
        return {int(line.split()[-1]) for line in lines if f' {field} ' in line}

    if values('direct_spatial_mv_pred_flag') != {int(direct == 'spatial')}:
        raise AssertionError(('unexpected B prediction mode', path))
    if values('cabac_init_idc') != ({run-1} if cabac else set()):
        raise AssertionError(('unexpected CABAC initialization', path))
    if run == 3 and values('first_mb_in_slice') != {0, 7, 14}:
        raise AssertionError(('unexpected B slice starts', path))


def check_bad_b_slices(path, first_frame):
    # Decode order starts with IDR, P, B. Keep sample offsets and sizes intact.
    packets = json.loads(subprocess.check_output([
        'ffprobe', '-v', 'error', '-show_entries', 'packet=pos,size', '-of', 'json', path],
        timeout=10))['packets']
    original = path.read_bytes()
    offset = int(packets[2]['pos'])
    end = offset + int(packets[2]['size'])
    slices = []
    while offset < end:
        start = offset+4
        offset = start+int.from_bytes(original[offset:start], 'big')
        if original[start] == 1:
            slices.append((start, offset))
    if len(slices) != 3 or end != offset:
        raise AssertionError(('unexpected B sample layout', path))
    start, stop = slices[1]
    damaged = path.with_suffix('.bad.mp4')
    dest = path.with_suffix('.bad.yuv')
    for name, at, replacement in [
            ('duplicate first macroblock', start+1, bytes([original[start+1] | 128])),
            ('reference slice', start, b'\x41'),
            ('corrupt payload', start+2, bytes(stop-start-2))]:
        damaged.write_bytes(original[:at]+replacement+original[at+len(replacement):])
        result = subprocess.run(command(damaged, dest), capture_output=True, timeout=5)
        if result.returncode != 1 or dest.exists() or result.stdout:
            raise AssertionError(('bad B slice accepted', path, name))
        pipe = subprocess.run(command(damaged), capture_output=True, timeout=5)
        if pipe.returncode != 1 or pipe.stdout not in (b'', first_frame):
            raise AssertionError(('partial B picture emitted', path, name))
    print('Malformed B slices leave no incomplete picture or output file')


def field_stream(crop):
    # Each sample contains a 16x16 field. The frame has 32 luma rows.
    window = '1'+ue(0)+ue(1)+ue(1)+ue(2) if crop else '0'
    sps = bytes([77, 0x40, 30]) + pack(ue(0)*4+ue(2)+'0'+ue(0)*2+'001'+window+'01')
    pps = pack(ue(0)*2+'00'+ue(0)*3+'000'+ue(0)*3+'1001')
    first = nal(0x67, sps)+nal(0x68, pps)
    header = ue(0)+ue(7)+ue(0)+'000010'+ue(0)+'000000'+se(0)+ue(1)+ue(25)
    planes = [bytes(base+8*y+x for y in range(side) for x in range(side))
              for base, side in [(16, 16), (40, 8), (144, 8)]]
    first += nal(0x65, pack(header)+b''.join(planes)+b'\x80')
    return first, planes


def field_p(frame, bottom, poc, block=None):
    header = ue(0)+ue(5)+ue(0)+f'{frame:04b}1{bottom}{poc:04b}'
    # Default list 0 selects the same parity when available.
    active = '0' if block is None else '1'+ue(1)
    data = ue(1) if block is None else block
    return nal(0x41, pack(header+active+'00'+se(0)+ue(1)+data+'1'))


def check_fields(folder):
    for crop in (False, True):
        first, planes = field_stream(crop)
        stream = first + field_p(0, 1, 1)
        # Select bottom 0 explicitly for top 1, then use same-parity P-skip.
        opposite = ue(0)+ue(0)+'0'+se(0)*2+ue(0)
        stream += field_p(1, 0, 2, opposite)+field_p(1, 1, 3)
        expected = bytearray()
        for pair in range(2):
            for plane, side in zip(planes, (16, 8, 8)):
                # The linear chroma ramp advances by two at a quarter-row shift.
                bottom = [value+2 if side == 8 and i < 56 else value
                          for i, value in enumerate(plane)]
                top = list(plane)
                if side == 8 and pair:
                    top = [(3*value+bottom[i-8 if i >= 8 else i]+2)//4
                           for i, value in enumerate(bottom)]
                unit = side//8 if crop else 0
                for row in range(unit, side-2*unit):
                    for field in (top, bottom):
                        expected.extend(field[row*side:(row+1)*side-unit])
        path = folder / f'fields-{crop}.mp4'
        compare_motion(path, stream, len(expected))
        if reference(path) != expected:
            raise AssertionError(('unexpected field weaving or chroma phase', crop))
    print('Field pairs match independent chroma interpolation, weaving, and crop expectations')


def check_field_boundaries(folder):
    first, _ = field_stream(False)
    bottom = field_p(0, 1, 1)
    pair = first+bottom
    stream = pair
    for i in range(1, 18):
        stream += field_p(i%16, 0, 2*i%16)+field_p(i%16, 1, (2*i+1)%16)
    # Cross the POC and frame number wraps, then reset on a new IDR pair.
    path = folder / 'field-wrap.mp4'
    compare_motion(path, stream+pair, 19*768)
    frames = reference(path)
    if frames != frames[:768]*19:
        raise AssertionError('P-skip changed a same-parity field')

    damaged = folder / 'bad-field.mp4'
    dest = folder / 'bad-field.yuv'
    for name, data in [
            ('missing bottom', first),
            ('duplicate top', first+field_p(0, 0, 1)),
            ('frame number mismatch', first+field_p(1, 1, 1)),
            ('duplicate POC', first+field_p(0, 1, 0)),
            ('backward POC', first+field_p(0, 1, 15)),
            ('unavailable reference', first+field_p(0, 1, 1, ue(1))),
            ('non-reference field', pair+nal(1, field_p(1, 0, 2)[5:])),
            ('incomplete second pair', pair+field_p(1, 0, 2))]:
        subprocess.run(['ffmpeg', '-v', 'fatal', '-y', '-f', 'h264', '-i', '-',
                        '-c', 'copy', damaged], input=data, check=True, timeout=5)
        if data.rsplit(b'\x00\x00\x00\x01', 1)[-1] not in damaged.read_bytes():
            raise AssertionError(('missing field fixture', name))
        result = subprocess.run(command(damaged, dest), capture_output=True, timeout=5)
        if result.returncode != 1 or dest.exists() or result.stdout:
            raise AssertionError(('invalid field accepted', name))
        pipe = subprocess.run(command(damaged), capture_output=True, timeout=5)
        allowed = (b'', frames[:768]) if name == 'incomplete second pair' else (b'',)
        if pipe.returncode != 1 or pipe.stdout not in allowed:
            raise AssertionError(('unexpected field output', name))
    print('Field wraparound, IDR resets, and invalid pair rejection checks passed')


def check_mbaff_pairs(folder):
    # Two rows of pairs. PCM on the left supplies distinct alternating lines.
    # Horizontal prediction on the right must preserve them in either mode.
    sps = bytes([77, 0x40, 30]) + pack(ue(0)*4+ue(3)+'0'+ue(1)*2+'011001')
    pps = pack(ue(0)*2+'00'+ue(0)*3+'000'+ue(0)*3+'1001')
    header = ue(0)+ue(7)+ue(0)+'00000'+ue(0)+'000000'+se(0)+ue(1)
    data = bytearray()
    expected = bytearray()
    for base, side in [(16, 16), (80, 8), (160, 8)]:
        for row in range(4*side):
            expected.extend(bytes([base+row])*(2*side))
    for band, field in enumerate((1, 0)):
        header += str(field)
        for member in range(2):
            data.extend(pack(header+ue(25)))
            header = ''
            for base, side in [(16, 16), (80, 8), (160, 8)]:
                for row in range(side):
                    line = 2*row+member if field else row+member*side
                    data.extend(bytes([base+2*band*side+line])*side)
        # The left PCM neighbor selects the fixed-length zero coefficient token.
        header = str(1-field)+(ue(2)+ue(1)+se(0)+'000011')*2
    data.extend(pack(header+'1'))
    packet = nal(0x65, data)
    path = folder / 'mixed-pairs.mp4'
    compare_motion(path, nal(0x67, sps)+nal(0x68, pps)+packet, len(expected))
    if reference(path) != expected:
        raise AssertionError('Mixed MBAFF prediction changed display rows')
    # An IDR resets the DPB even if the SPS allows several references.
    second_header = ue(0)+ue(7)+ue(0)+'00000'+ue(1)+'000000'+se(0)+ue(1)+'1'+ue(25)
    second = nal(0x65, pack(second_header)+data[5:])
    compare_motion(folder / 'pair-reset.mp4', nal(0x67, sps)+nal(0x68, pps)+packet+second,
                   2*len(expected))
    print('Horizontal MBAFF prediction preserves rows across both mixed boundaries')
    # Patch one sample without changing MP4 offsets or sizes.
    original = path.read_bytes()
    target = packet[4:]
    if original.count(target) != 1:
        raise AssertionError('Missing MBAFF sample')
    dest = folder / 'bad-pairs.yuv'
    for name, index, mask in [('field picture', 2, 4), ('PCM alignment', 5, 1),
                              ('missing stop bit', -1, target[-1])]:
        damaged = bytearray(target)
        damaged[index] ^= mask
        path.write_bytes(original.replace(target, damaged))
        for output in (dest, '-'):
            result = subprocess.run(command(path, output), capture_output=True, timeout=5)
            if result.returncode != 1 or dest.exists() or result.stdout:
                raise AssertionError(('bad MBAFF sample accepted', name))


def check_mbaff_x264(folder):
    for size, order, options in [('16x32', 'tff', 'deblock=0,0'),
                                 ('96x64', 'bff', 'no-deblock=1'),
                                 ('192x108', 'tff', 'deblock=2,1'),
                                 ('720x480', 'tff', 'deblock=0,0')]:
        path = folder / f'mbaff-{size}.mp4'
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                        f'testsrc2=s={size}:r=4:d=1', '-vf', f'interlace=scan={order}:lowpass=off',
                        '-c:v', 'libx264', '-profile:v', 'main', '-crf', '23', '-x264-params',
                        f'threads=1:keyint=1:cabac=0:{order}=1:{options}', path],
                       check=True, timeout=15)
        trace = subprocess.run(['ffmpeg', '-v', 'info', '-i', path, '-c', 'copy',
                                '-bsf:v', 'trace_headers', '-f', 'null', '-'],
                               check=True, capture_output=True, text=True, timeout=15)
        lines = trace.stderr.splitlines()
        for field, value in [('mb_adaptive_frame_field_flag', 1), ('field_pic_flag', 0),
                             ('disable_deblocking_filter_idc', int(options == 'no-deblock=1'))]:
            if {int(line.split()[-1]) for line in lines if f' {field} ' in line} != {value}:
                raise AssertionError(('unexpected MBAFF header', size, field))
        width, height = map(int, size.split('x'))
        actual = subprocess.check_output(command(path), timeout=10)
        if len(actual) != width*height*3 or actual != reference(path):
            raise AssertionError(('MBAFF picture mismatch', size))
        if size == '192x108' and actual == reference(path, 'all'):
            raise AssertionError('MBAFF fixture did not exercise filtering')
    print('MBAFF I pictures match FFmpeg across cropping, field orders, and filter settings')


def check_mbaff_inter(folder):
    for size, run, refs, order, filtering in [
            ('192x108', 0, 1, 'tff', True), ('320x240', 2, 3, 'tff', True),
            ('128x96', 1, 1, 'bff', True), ('320x240', 2, 3, 'bff', True),
            ('720x480', 3, 3, 'tff', False), ('720x480', 3, 3, 'bff', False)]:
        path = folder / f'mbaff-inter-{size}-{order}.mp4'
        params = (f'threads=1:ref={refs}:bframes={run}:b-pyramid=none:b-adapt=0:'
                  f'direct=spatial:weightb=0:weightp=0:scenecut=0:cabac=0:{order}=1')
        if not filtering:
            params += ':no-deblock=1'
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                        f'testsrc2=s={size}:r=32:d=1', '-vf', f'interlace=scan={order}:lowpass=off',
                        '-c:v', 'libx264', '-profile:v', 'main', '-crf', '23',
                        '-x264-params', params, path], check=True, timeout=20)
        trace = subprocess.run(['ffmpeg', '-v', 'info', '-i', path, '-c', 'copy',
                                '-bsf:v', 'trace_headers', '-f', 'null', '-'],
                               check=True, capture_output=True, text=True, timeout=15)
        lines = trace.stderr.splitlines()
        for field, values in [
                ('mb_adaptive_frame_field_flag', {1}), ('field_pic_flag', {0}),
                ('delta_pic_order_cnt_bottom', {1 if order == 'tff' else -1}),
                ('disable_deblocking_filter_idc', {int(not filtering)}),
                ('direct_spatial_mv_pred_flag', {1} if run else set())]:
            if {int(line.split()[-1]) for line in lines if f' {field} ' in line} != values:
                raise AssertionError(('unexpected MBAFF inter header', path, field))
        types = ''.join(subprocess.check_output([
            'ffprobe', '-v', 'error', '-show_entries', 'frame=pict_type', '-of',
            'default=nw=1:nk=1', path], text=True, timeout=10).split())
        if len(types) != 16 or 'P' not in types or 'B'*run not in types:
            raise AssertionError(('unexpected MBAFF picture types', path, types))
        width, height = map(int, size.split('x'))
        actual = subprocess.check_output(command(path), timeout=20)
        if len(actual) != 16*width*height*3//2 or actual != reference(path):
            raise AssertionError(('MBAFF inter mismatch', path))
    print('MBAFF P and spatial B pictures match FFmpeg for both field orders')


def check_mbaff_initial_fields(folder):
    # Weave two independent PCM fields, then reuse the frame with a P skip run.
    sps = bytes([77, 0x40, 30])+pack(ue(0)*4+ue(2)+'0'+ue(0)*2+'011001')
    pps = pack(ue(0)*2+'01'+ue(0)*3+'000'+ue(0)*3+'1001')
    prefix = nal(0x67, sps)+nal(0x68, pps)

    def field(bottom, poc, idr=False, frame=0, offset=0):
        header = ue(0)+ue(7)+ue(0)+f'{frame:04b}1{bottom}'
        header += (ue(0) if idr else '')+f'{poc:04b}'+('00' if idr else '0')
        header += se(0)+ue(1)+ue(25)
        pixels = b''.join(bytes([value+bottom*80+offset])*size for value, size in
                          [(30, 256), (60, 64), (90, 64)])
        return nal(0x65 if idr else 0x41, pack(header)+pixels+b'\x80')

    expected = b''.join((bytes([value])*side+bytes([value+80])*side)*side
                        for value, side in [(30, 16), (60, 8), (90, 8)])
    for bottom in (0, 1):
        first = field(bottom, 0, True)
        second = field(1-bottom, 1)
        header = ue(0)+ue(5)+ue(0)+f'00010{2+bottom:04b}'+se(1-2*bottom)
        skip = nal(0x41, pack(header+'000'+se(0)+ue(1)+ue(2)+'1'))
        compare_ordered_planes(folder / f'mbaff-weave-{bottom}.mp4',
                               prefix+first+second+skip, expected*2)
        reject_packet(folder, prefix, 'missing complementary field', first)
        for name, packet in [
                ('repeated parity', field(bottom, 1)),
                ('frame before complement', skip),
                ('mismatched frame number', field(1-bottom, 1, frame=1)),
                ('backward field order', field(1-bottom, 15))]:
            reject_packet(folder, prefix+first, 'MBAFF '+name, packet)

    # Decode a second reference pair from the woven P frame. A skip in
    # each field selects the same parity of the previous frame.
    def field_skip(frame, bottom, poc):
        header = ue(0)+ue(5)+ue(0)+f'{frame:04b}1{bottom}{poc:04b}'
        return nal(0x41, pack(header+'000'+se(0)+ue(1)+ue(1)+'1'))

    data = prefix+field(0, 0, True)+field(1, 1)
    header = ue(0)+ue(5)+ue(0)+'000100010'+se(1)
    data += nal(0x41, pack(header+'000'+se(0)+ue(1)+ue(2)+'1'))
    top = field_skip(2, 0, 4)
    pair = data+top+field_skip(2, 1, 5)
    header = ue(0)+ue(5)+ue(0)+'001100110'+se(1)
    final = nal(0x41, pack(header+'000'+se(0)+ue(1)+ue(2)+'1'))
    compare_ordered_planes(folder / 'mbaff-field-switch.mp4', pair+final, expected*4)
    reject_packet(folder, data, 'missing P field complement', top)
    reject_packet(folder, data+top, 'repeated top P field', field_skip(2, 0, 5))
    reject_packet(folder, data+top, 'frame interrupts a P field pair', final)

    def b_field(bottom, poc, frame=2):
        header = ue(0)+ue(6)+ue(0)+f'{frame:04b}1{bottom}{poc:04b}'
        return nal(1, pack(header+'0000'+se(0)+ue(1)+ue(1)+'1'))

    # The future pair adds 40 to every plane. Direct B fields must
    # preserve parity and average the two anchors before weaving.
    anchors = prefix+field(0, 0, True)+field(1, 1)
    anchors += field(0, 4, frame=1, offset=40)+field(1, 5, frame=1, offset=40)
    stream = anchors+b_field(0, 2)+b_field(1, 3)
    compare_ordered_planes(folder / 'mbaff-b-fields.mp4', stream,
                           expected+bytes(v+20 for v in expected)+bytes(v+40 for v in expected))
    window = '1'+ue(0)*2+ue(1)*2
    cropped_sps = sps[:3]+pack(ue(0)*4+ue(2)+'0'+ue(0)*2+'011'+window+'01')
    cropped = nal(0x67, cropped_sps)+nal(0x68, pps)+stream[len(prefix):]
    visible = b''.join((bytes([v])*side+bytes([v+80])*side)*(side*3//4)
                       for v, side in [(30, 16), (60, 8), (90, 8)])
    compare_ordered_planes(folder / 'cropped-mbaff-b-fields.mp4', cropped,
                           visible+bytes(v+20 for v in visible)+bytes(v+40 for v in visible))
    # The next top P field uses the oldest pair, which leaves the two-slot
    # buffer before a direct B field tries to use that motion.
    header = ue(0)+ue(5)+ue(0)+'0010101000'+'1'+ue(3)+'00'+se(0)+ue(1)
    block = ue(0)+ue(0)+ue(2)+se(0)*2+ue(0)
    older = anchors+nal(0x41, pack(header+block+'1'))+field_skip(2, 1, 9)
    retained = bytes(v+40 for v in expected)
    mixed = b''.join((bytes([v])*side+bytes([v+120])*side)*side
                     for v, side in [(30, 16), (60, 8), (90, 8)])
    compare_ordered_planes(folder / 'mbaff-before-eviction.mp4', older, expected+retained+mixed)
    reject_packet(folder, older, 'evicted MBAFF field reference', b_field(0, 6, 3), b_field(1, 7, 3))
    reject_packet(folder, anchors, 'bottom B field without top', b_field(1, 3))
    reject_packet(folder, anchors, 'incomplete B pair', b_field(0, 2))
    reject_packet(folder, anchors+b_field(0, 2), 'duplicate B field parity', b_field(0, 3))
    reject_packet(folder, anchors+b_field(0, 2), 'reference interrupts B pair', field_skip(2, 0, 6),
                  field_skip(2, 1, 7))


def check_mbaff_order(folder):
    # One macroblock pair per picture. Decode the IDR before two leading P
    # pictures, then decode a second anchor before the intervening B picture.
    sps = bytes([77, 0x40, 30])+pack(ue(0)*4+ue(3)+'0'+ue(0)*2+'011001')
    pps = pack(ue(0)*2+'01'+ue(0)*3+'000'+ue(0)*3+'1001')
    prefix = nal(0x67, sps)+nal(0x68, pps)
    idr = ue(0)+ue(7)+ue(0)+'00000'+ue(0)+'0000'+se(1)+'00'+se(0)+ue(1)
    first = nal(0x65, pack(idr+'0'+ue(25))+bytes([40])*384+
                pack(ue(25))+bytes([40])*384+b'\x80')

    def p_header(poc, reference=False, frame=1):
        marking = '0' if reference else ''
        return ue(0)+ue(5)+ue(0)+f'{frame:04b}0{poc:04b}'+se(1)+'00'+marking+se(0)+ue(1)

    def leading(poc, value):
        return nal(1, pack(p_header(poc)+ue(0)+'0'+ue(30))+bytes([value])*384+
                   pack(ue(0)+ue(30))+bytes([value])*384+b'\x80')

    # The skipped top member inherits field coding from the coded bottom member.
    anchor = nal(0x41, pack(p_header(4, True)+ue(1)+'1'+ue(30))+bytes([200])*384+b'\x80')

    def b_skip(poc=2, spatial=1, run=2, frame=2):
        header = ue(0)+ue(6)+ue(0)+f'{frame:04b}0{poc:04b}'+se(1)+f'{spatial}000'+se(0)+ue(1)
        return nal(1, pack(header+ue(run)+'1'))

    # A three-pixel anchor displacement gives one- and two-pixel B motion.
    # Clamping the two predictors separately also checks edge extension.
    row = bytes(range(16, 144, 8))
    pcm = row*16+bytes([128])*128
    ramp = nal(0x65, pack(idr+'0'+ue(25))+pcm+pack(ue(25))+pcm+b'\x80')
    for sign in (-1, 1):
        blocks = ue(0)+'0'+ue(0)+se(sign*12)+se(0)+ue(0)
        blocks += ue(0)*2+se(0)*2+ue(0)
        moved = nal(0x41, pack(p_header(6, True)+blocks+'1'))
        data = prefix+ramp+moved+b_skip(2, 0)+b_skip(4, 0)
        planes = bytearray()
        for step in range(4):
            predicted = bytearray()
            for x in range(16):
                past = row[max(0, min(15, x+sign*step))]
                future_x = max(0, min(15, x+sign*(step-3)))
                future = row[max(0, min(15, future_x+sign*3))]
                predicted.append(past if step == 0 else (past+future+1)//2)
            planes += predicted*32+bytes([128])*256
        compare_ordered_planes(folder / f'mbaff-motion-{sign}.mp4', data, planes)

        # A later PCM anchor is decoded before both B pictures. Their motion
        # must still come from the displaced anchor in the previous slot.
        header = p_header(8, True, frame=2)
        later = nal(0x41, pack(header+ue(0)+'0'+ue(30))+bytes([200])*384+
                    pack(ue(0)+ue(30))+bytes([200])*384+b'\x80')
        pending = prefix+ramp+moved+later
        delayed = pending+b_skip(2, 0, frame=3)+b_skip(4, 0, frame=3)
        compare_ordered_planes(folder / f'mbaff-delayed-{sign}.mp4', delayed,
                               planes+bytes([200])*768)
        reject_packet(folder, pending, 'B at pending anchor POC', b_skip(6, 0, frame=3))

    middle = b_skip()
    stream = prefix+first+leading(12, 12)+leading(14, 24)+anchor+middle+nal(11, b'')
    expected = bytes([12])*768+bytes([24])*768+bytes([40])*768
    for value in (120, 200):
        for side in (16, 8, 8):
            expected += (bytes([40])*side+bytes([value])*side)*side
    path = folder / 'mbaff-order.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'h264', '-i', '-', '-c', 'copy', path],
                   input=stream, check=True, timeout=10)
    decoded = subprocess.check_output(['ffmpeg', '-v', 'error', '-xerror', '-f', 'h264',
                                       '-i', '-', '-fps_mode', 'passthrough', '-f', 'rawvideo', '-'],
                                      input=stream, timeout=10)
    if decoded != expected or subprocess.check_output(command(path), timeout=10) != expected:
        raise AssertionError(('MBAFF order or parity mismatch', decoded[::384]))
    temporal = stream.replace(middle, b_skip(spatial=0))
    compare_ordered_planes(folder / 'mbaff-temporal.mp4', temporal, expected)
    reject_packet(folder, prefix+first+anchor, 'oversized MBAFF skip run', b_skip(run=3))
    original = path.read_bytes()
    dest = folder / 'mbaff-invalid.yuv'
    for name, packet, replacement in [
            ('duplicate leading POC', leading(14, 24), leading(12, 24)),
            ('leading POC after IDR', leading(12, 12), leading(2, 12)),
            ('B outside anchors', middle, b_skip(poc=6)),
            ('temporal B outside anchors', middle, b_skip(poc=6, spatial=0)),
            ('invalid end marker payload', middle, bytes(4)+b'\x0b'+middle[5:])]:
        target = packet[4:]
        if original.count(target) != 1 or len(replacement) != len(packet) or target == replacement[4:]:
            raise AssertionError(('invalid MBAFF fixture', name))
        path.write_bytes(original.replace(target, replacement[4:]))
        result = subprocess.run(command(path, dest), capture_output=True, timeout=5)
        if result.returncode != 1 or result.stdout or dest.exists():
            raise AssertionError(('bad MBAFF inter sample accepted', name))
        pipe = subprocess.run(command(path), capture_output=True, timeout=5)
        if pipe.returncode != 1 or len(pipe.stdout)%768 or not expected.startswith(pipe.stdout):
            raise AssertionError(('MBAFF rejection emitted incorrect prefix', name))
    print('MBAFF leading P pictures, mixed skips, B averaging, and rejection checks passed')


def check_paff_references(folder):
    for crop in (False, True):
        first, _ = field_stream(crop)
        stream = first+field_p(0, 1, 1)
        # The skipped frame references the woven pair. Both following fields
        # must recover their own parity from that frame after window eviction.
        for frame in range(1, 19):
            n, poc = frame%16, (2*frame)%16
            if frame%2:
                header = ue(0)+ue(5)+ue(0)+f'{n:04b}0{poc:04b}'+'000'+se(0)+ue(1)
                stream += nal(0x41, pack(header+ue(2)+'1'))
            else:
                stream += field_p(n, 0, poc)+field_p(n, 1, poc+1)
        path = folder / f'paff-references-{crop}.mp4'
        size = 14*20*3//2 if crop else 768
        compare_motion(path, stream, 19*size)
        actual = subprocess.check_output(command(path), timeout=10)
        if actual != actual[:size]*19:
            raise AssertionError(('PAFF reference conversion changed rows', crop))
    print('PAFF reference conversions preserve both parities across crop and POC wraps')


def check_paff_order(folder):
    sps = bytes([77, 0x40, 30])+pack(ue(0)*4+ue(2)+'0'+ue(0)*2+'001001')
    pps = pack(ue(0)*2+'00'+ue(0)*3+'000'+ue(0)*3+'1001')
    idr = ue(0)+ue(7)+ue(0)+'000010'+ue(0)+'000000'+se(0)+ue(1)+ue(25)
    prefix = nal(0x67, sps)+nal(0x68, pps)
    prefix += nal(0x65, pack(idr)+bytes([40])*384+b'\x80')+field_p(0, 1, 1)

    def reference(delta=''):
        header = ue(0)+ue(7)+ue(0)+'00010'+'0110'+delta+'0'+se(0)+ue(1)+ue(25)
        return nal(0x61, pack(header)+bytes([201])*384+pack(ue(25))+bytes([201])*384+b'\x80')

    anchor = reference()

    def skip(poc, bottom=None, spatial=0, leading=False, first=0, run=None, delta=''):
        mode = '0' if bottom is None else f'1{bottom}'
        frame = 1 if leading else 2
        flags = '00' if leading else f'{spatial}000'
        header = ue(first)+ue(5 if leading else 6)+ue(0)+f'{frame:04b}{mode}{poc:04b}'+delta
        if run is None:
            run = 2 if bottom is None else 1
        return nal(1, pack(header+flags+se(0)+ue(1)+ue(run)+'1'))

    lead = skip(12, 0, leading=True)+skip(13, 1, leading=True)+skip(14, leading=True)
    stream = prefix+lead+anchor+skip(2, 0)+skip(3, 1)+skip(4)
    expected = b''.join(bytes([value])*768 for value in (40, 40, 40, 121, 121, 201))
    path = folder / 'paff-order.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'h264', '-i', '-', '-c', 'copy', path],
                   input=stream, check=True, timeout=10)
    decoded = subprocess.check_output(['ffmpeg', '-v', 'error', '-xerror', '-f', 'h264',
                                       '-i', '-', '-fps_mode', 'passthrough', '-f', 'rawvideo', '-'],
                                      input=stream, timeout=10)
    if decoded != expected or subprocess.check_output(command(path), timeout=10) != expected:
        raise AssertionError(('PAFF order or averaging mismatch', decoded[::384]))
    for name, packet in [('orphan bottom', skip(3, 1)), ('missing bottom', skip(2, 0)),
                         ('outside anchors', skip(8))]:
        reject_packet(folder, prefix+anchor, 'PAFF '+name, packet)
    # Exercise both directions of the frame/field conversion for direct
    # prediction, including the rounded average of 40 and 201.
    spatial = skip(2, 0, spatial=1)+skip(3, 1, spatial=1)+skip(4, spatial=1)
    compare_ordered_planes(folder / 'paff-spatial-frame.mp4', prefix+anchor+spatial, expected[2*768:])

    def pcm_field(bottom):
        header = ue(0)+ue(7)+ue(0)+f'00011{bottom}{6+bottom:04b}0'+se(0)+ue(1)+ue(25)
        return nal(0x61, pack(header)+bytes([201])*384+b'\x80')

    paired = prefix+pcm_field(0)+pcm_field(1)
    compare_ordered_planes(folder / 'paff-spatial-fields.mp4', paired+spatial, expected[2*768:])
    reject_packet(folder, prefix+anchor+skip(2, 0), 'PAFF duplicate POC', skip(2, 1))
    partial = prefix+anchor+skip(4, run=1)
    compare_ordered_planes(folder / 'paff-slices.mp4', partial+skip(4, first=1, run=1),
                         bytes([40])*768+bytes([121])*768+bytes([201])*768)
    reject_packet(folder, partial, 'PAFF slice past end', skip(4, first=2, run=1))
    reject_packet(folder, partial, 'PAFF inconsistent slice POC', skip(5, first=1, run=1))

    # The frame at POC 6 contains fields at 6 and 7. The B frame at 4
    # also signals a one-tick offset between its two fields.
    pps = pack(ue(0)*2+'01'+ue(0)*3+'000'+ue(0)*3+'1001')
    timed = nal(0x67, sps)+nal(0x68, pps)
    timed += nal(0x65, pack(idr)+bytes([40])*384+b'\x80')+field_p(0, 1, 1)
    timed_anchor = timed+reference(se(1))
    data = timed_anchor+skip(2, 0)+skip(3, 1)+skip(4, delta=se(1))
    compare_ordered_planes(folder / 'paff-offset.mp4', data, expected[2*768:])
    for offset in (-1, 2):
        reject_packet(folder, timed, 'unsupported PAFF anchor offset', reference(se(offset)))
        reject_packet(folder, timed_anchor, 'unsupported PAFF B offset', skip(4, delta=se(offset)))
    partial = timed_anchor+skip(4, run=1, delta=se(1))
    reject_packet(folder, partial, 'inconsistent PAFF slice offsets', skip(4, first=1, run=1, delta=se(0)))
    print('PAFF leading P pictures, spatial and temporal B prediction, and rejection checks passed')


def check_cabac_pcm(folder):
    # One 16x16 I_PCM block at QP 12. The first termination selects PCM,
    # the second ends the slice after arithmetic decoding restarts.
    sets = bytes.fromhex('00000001674d400addec044000000300400000030183c489e0'
                         '0000000168ee03b2c8')
    header = bytes.fromhex('88843afefc')
    planes = random.Random(94).randbytes(384)
    restart = bytes.fromhex('fec0')
    packet = nal(0x65, header+planes+restart)
    path = folder / 'cabac-pcm.mp4'
    compare_motion(path, sets+packet, len(planes))
    if subprocess.check_output(command(path), timeout=5) != planes:
        raise AssertionError('CABAC PCM changed the source planes')
    for name, payload in [('short planes', header+planes[:-1]),
                          ('missing restart', header+planes),
                          ('invalid offset', header+planes+b'\xff\x80'),
                          ('nonzero padding', header[:-1]+b'\xfd'+planes+restart)]:
        reject_packet(folder, sets+packet, 'CABAC PCM '+name, nal(0x65, payload))
    reject_packet(folder, sets+packet, 'end of sequence payload', nal(10, b'\x80'))
    print('CABAC PCM preserves the source planes and rejects invalid restarts')


def compare_ordered_planes(path, stream, expected):
    # Remux only the native input. Derive presentation order from Annex B.
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'h264', '-i', '-', '-c', 'copy', path],
                   input=stream, check=True, timeout=10)
    decoded = subprocess.check_output(['ffmpeg', '-v', 'error', '-xerror', '-f', 'h264',
                                       '-i', '-', '-fps_mode', 'passthrough', '-f', 'rawvideo', '-'],
                                      input=stream, timeout=10)
    actual = subprocess.check_output(command(path), timeout=10)
    if decoded != expected or actual != expected:
        raise AssertionError((path.name, 'decoded plane mismatch', decoded[::256], actual[::256]))


def check_mixed_cabac_slices(folder):
    # Three independently coded macroblocks per picture at QP 12.
    sps = bytes([77, 0x40, 30])+pack(ue(0)*4+ue(4)+'0'+ue(0)+ue(2)+'11001')
    pps = pack(ue(0)*2+'10'+ue(0)*3+'000'+se(-14)+se(0)*2+'1001')
    prefix = nal(0x67, sps)+nal(0x68, pps)

    def fragment(first, kind, frame, poc, value=0, reference=True):
        idr = frame == 0
        mode = kind%5
        header = ue(first)+ue(kind)+ue(0)+f'{frame:04b}'+(ue(0) if idr else '')+f'{poc:04b}'
        header += ('00', '0000', '')[mode]
        header += '00' if idr else '0' if reference else ''
        header += (ue(0) if mode != 2 else '')+se(0)+ue(1)
        header += '1'*(-len(header)%8)
        # P-skip and temporal B-skip each terminate after one macroblock.
        body = (bytes.fromhex('fef0'), bytes.fromhex('c1c0'),
                bytes.fromhex('fefc')+bytes([value])*384+bytes.fromhex('fec0'))[mode]
        return nal(0x65 if idr else 0x41 if reference else 1, pack(header)+body)

    def planes(values):
        return b''.join(bytes([v])*size for size in (256, 64, 64) for v in values)

    start = prefix+b''.join(fragment(i, 2, 0, 0, 40) for i in range(3))
    anchor = b''.join(fragment(i, kind, 1, 4, 200) for i, kind in enumerate((2, 0, 2)))
    for ref in (False, True):
        middle = b''.join(fragment(i, kind, 2, 2, 80, ref) for i, kind in enumerate((2, 0, 1)))
        last = b''.join(fragment(i, 0, 2+int(ref), 6) for i in range(3))
        stream = start+anchor+middle+last
        path = folder / f'mixed-cabac-{ref}.mp4'
        first = planes([40]*3)
        future = planes([200, 40, 200])
        between = planes([80, 40, 120])
        expected = first+between+future+(between if ref else future)
        compare_ordered_planes(path, stream, expected)
    partial = start+anchor+fragment(0, 2, 2, 2, 80)+fragment(1, 0, 2, 2)
    for name, packet in [
            ('uniform B declaration', fragment(2, 6, 2, 2)),
            ('inconsistent reference status', fragment(2, 1, 2, 2, reference=False)),
            ('inconsistent picture order', fragment(2, 1, 2, 3)),
            ('truncated B slice', fragment(2, 1, 2, 2)[:-1])]:
        reject_packet(folder, partial, name, packet)
    reject_packet(folder, start+fragment(0, 7, 1, 4, 200),
                  'uniform I declaration', fragment(1, 0, 1, 4))
    print('Mixed CABAC slice types preserve display order and reference marking')


def check_cabac_fields(folder):
    sps = bytes([77, 0x40, 30])+pack(ue(0)*4+ue(2)+'0'+ue(0)*2+'001001')
    pps = pack(ue(0)*2+'10'+ue(0)*3+'000'+se(-14)+se(0)*2+'1001')
    prefix = nal(0x67, sps)+nal(0x68, pps)

    def field(frame, bottom, poc, value=None, init=0):
        idr = frame == 0 and not bottom
        header = ue(0)+ue(6 if value is None else 7)+ue(0)+f'{frame:04b}1{bottom}'
        header += (ue(0) if idr else '')+f'{poc:04b}'
        header += '0000'+ue(init) if value is None else '00' if idr else '0'
        header += se(0)+ue(1)
        header += '1'*(-len(header)%8)
        body = bytes.fromhex('c1c0') if value is None else (
            bytes.fromhex('fefc')+bytes([value])*384+bytes.fromhex('fec0'))
        return nal(1 if value is None else 0x65 if idr else 0x41, pack(header)+body)

    anchors = prefix+field(0, 0, 0, 40)+field(0, 1, 1, 60)
    anchors += field(1, 0, 4, 201)+field(1, 1, 5, 221)
    stream = anchors+field(2, 0, 2)+field(2, 1, 3)
    path = folder / 'cabac-fields.mp4'
    expected = bytearray()
    for top, bottom in [(40, 60), (121, 141), (201, 221)]:
        for side in (16, 8, 8):
            expected += (bytes([top])*side+bytes([bottom])*side)*side
    compare_ordered_planes(path, stream, expected)
    reject_packet(folder, anchors, 'invalid field initialization', field(2, 0, 2, init=3))
    reject_packet(folder, anchors+field(2, 0, 2), 'truncated bottom field', field(2, 1, 3)[:-1])
    # Both leading fields and the following full frame use P skip. A second
    # full frame becomes a reference after the complementary IDR pair.
    def skip(poc, parity=None, reference=False):
        flags = '0' if parity is None else f'1{parity}'
        header = ue(0)+ue(5)+ue(0)+f'0001{flags}{poc:04b}00'
        header += ('0' if reference else '')+ue(0)+se(0)+ue(1)
        header += '1'*(-len(header)%8)
        body = bytes.fromhex('feb0' if parity is None else 'fef0')
        return nal(0x41 if reference else 1, pack(header)+body)

    initial = prefix+field(0, 0, 0, 40)+field(0, 1, 1, 60)
    leading = initial+skip(12, 0)+skip(13, 1)+skip(14)
    compare_ordered_planes(folder / 'cabac-paff.mp4', leading+skip(4, reference=True),
                           expected[:768]*4)
    reject_packet(folder, initial+skip(12, 0), 'missing CABAC complement', skip(14))
    reject_packet(folder, initial, 'truncated CABAC frame', skip(14)[:-1])
    # Field parity stays distinct even when both members have the same POC.
    high = bytes([100, 0, 30])+pack(ue(0)+ue(1)+ue(0)*2+'00'+ue(0)*3+ue(2)+'0'+ue(0)*2+'001001')
    pair = nal(0x67, high)+nal(0x68, pps)+field(0, 0, 0, 40)+field(0, 1, 0, 60)
    pair += field(1, 0, 4, 201)+field(1, 1, 4, 221)
    compare_ordered_planes(folder / 'high-equal-poc.mp4', pair+field(2, 0, 2)+field(2, 1, 2), expected)
    reject_packet(folder, pair+field(2, 0, 2), 'backward bottom POC', field(2, 1, 1))
    print('CABAC temporal B fields preserve parity and rounded averages')


def check_field_order_cycles(folder):
    # One PCM block per reference field. Alternate temporal and spatial
    # direct prediction with distinct top and bottom sample values.
    pps = pack(ue(0)*2+'00'+ue(0)*3+'000'+ue(0)*3+'1001')
    for implicit in (False, True):
        cycle = ue(1)+str(int(implicit))+se(-2)+se(1)+ue(1)+se(4)
        sps = bytes([77, 0x40, 30])+pack(ue(0)*2+cycle+ue(3)+'0'+ue(0)*2+'001001')
        stream = nal(0x67, sps)+nal(0x68, pps)
        expected = bytearray()

        def picture(level):
            for side in (16, 8, 8):
                expected.extend((bytes([level])*side+bytes([level+20])*side)*side)

        def field(n, bottom, level=None, delta=0):
            idr = n == 0 and not bottom
            header = ue(0)+ue(6 if level is None else 7)+ue(0)+f'{n%16:04b}1{bottom}'
            header += ue(0) if idr else ''
            header += '' if implicit else se(delta)
            if level is None:
                return nal(1, pack(header+f'{n%2}000'+se(0)+ue(1)+ue(1)+'1'))
            header += '00' if idr else '0'
            return nal(0x65 if idr else 0x41, pack(header+se(0)+ue(1)+ue(25))+
                       bytes([level+20*bottom])*384+b'\x80')

        for n in range(18):
            value = 30+n*7
            stream += field(n, 0, value)+field(n, 1, value)
            if n:
                stream += field(n+1, 0)+field(n+1, 1)
                picture(value-3)
            picture(value)
        compare_ordered_planes(folder / f'field-cycle-{implicit}.mp4', stream, expected)
        if not implicit:
            reject_packet(folder, stream+field(18, 0, 170), 'duplicate field order from delta',
                          field(18, 1, 170, -1))
    print('Type 1 field order matches known planes across frame number wrap')


def check_pair_marking(folder):
    cycle = ue(1)+'0'+se(-2)+se(1)+ue(1)+se(6)
    sps = bytes([88, 0x60, 30])+pack(ue(0)+ue(12)+cycle+ue(3)+'0'+ue(0)*2+'001001')
    pps = pack(ue(0)*2+'01'+ue(0)*3+'000'+ue(0)*3+'1001')
    start = nal(0x67, sps)+nal(0x68, pps)

    def ops(*values):
        return '1'+''.join(map(ue, values))+ue(0)

    def pcm(frame, bottom, value, marking='0'):
        idr = frame == 0 and not bottom
        header = ue(0)+ue(7)+ue(0)+f'{frame:016b}1{bottom}'
        header += (ue(0) if idr else '')+se(0)+marking+se(0)+ue(1)+ue(25)
        return nal(0x65 if idr else 0x41, pack(header)+bytes([value])*384+b'\x80')

    def skip(frame, index, bottom=None, op=2):
        header = ue(0)+ue(5)+ue(0)+f'{frame:016b}'
        header += '0'+se(0)*2 if bottom is None else f'1{bottom}'+se(0)
        header += '01'+ue(op)+ue(index)+ue(3)+'0'+se(0)+ue(1)
        return nal(0x41, pack(header+ue(2 if bottom is None else 1)+'1'))

    def rows(top, bottom):
        return b''.join((bytes([top])*s+bytes([bottom])*s)*s for s in (16, 8, 8))

    # Promote both IDR fields to long-term index 0. LongTermPicNum 0
    # selects the opposite parity, while a frame reads both fields in order.
    first = start+pcm(0, 0, 40, '00')+pcm(0, 1, 80, ops(4, 1))
    pair = first+pcm(1, 0, 120, ops(3, 1, 0, 3, 2, 0))+pcm(1, 1, 160)
    stream = pair+skip(2, 0, 0)+skip(2, 0, 1)+skip(3, 0)+skip(4, 1, 0)+skip(4, 1, 1)
    expected = rows(40, 80)+rows(120, 160)+rows(80, 40)+rows(40, 80)*2
    compare_ordered_planes(folder / 'pair-marking.mp4', stream, expected)
    # Select the preceding bottom field, then the current top field.
    short = pair+skip(2, 2, 0, op=0)+skip(2, 0, 1, op=0)
    compare_ordered_planes(folder / 'short-field-list.mp4', short,
                           rows(40, 80)+rows(120, 160)+rows(160, 160))
    # A 16-bit frame number permits field distances above 65536. A missing
    # short-term field at distance 65537 must never resolve to long-term 0.
    reject_packet(folder, pair, 'short field distance aliases long-term index',
                  skip(2, 65536, 0, op=0), skip(2, 0, 1))
    reject_packet(folder, first, 'missing field promotion', pcm(1, 0, 120, ops(3, 1, 0)), pcm(1, 1, 160))
    reject_packet(folder, first, 'mismatched field promotion',
                  pcm(1, 0, 120, ops(3, 1, 0, 3, 4, 0)), pcm(1, 1, 160))
    reject_packet(folder, pair, 'absent long-term field', skip(2, 2, 0), skip(2, 0, 1))
    reject_packet(folder, pair, 'absent long-term frame', skip(2, 1))

    def direct(frame, bottom, spatial=0):
        header = ue(0)+ue(6)+ue(0)+f'{frame:016b}1{bottom}'+se(0)
        return nal(1, pack(header+f'{spatial}000'+se(0)+ue(1)+ue(1)+'1'))

    # With only one short-term pair, both lists start out identical.
    # Swapping the first two entries of list 1 averages opposite fields.
    data = pair+direct(2, 0)+direct(2, 1)
    data += pcm(2, 0, 200)+pcm(2, 1, 220)+direct(3, 0)+direct(3, 1)
    expected = rows(40, 80)+rows(140, 140)+rows(120, 160)+rows(160, 190)+rows(200, 220)
    compare_ordered_planes(folder / 'marked-b-fields.mp4', data, expected)
    reject_packet(folder, pair, 'unsupported spatial B fields with marking',
                  direct(2, 0, 1), direct(2, 1, 1))

    def long_field(bottom, index):
        header = ue(0)+ue(6)+ue(0)+f'{3:016b}1{bottom}'+se(0)
        header += '01'+ue(5)+ue(0)+'00'+se(0)+ue(1)
        block = ue(0)+ue(1)+ue(index)+se(0)*2+ue(0)
        return nal(1, pack(header+block+'1'))

    # The long-term IDR follows the past and future short-term pairs.
    anchors = pair+pcm(2, 0, 200)+pcm(2, 1, 220)
    for index, values in [(4, (40, 80)), (5, (80, 40))]:
        data = anchors+long_field(0, index)+long_field(1, index)
        expected = rows(40, 80)+rows(120, 160)+rows(*values)+rows(200, 220)
        compare_ordered_planes(folder / f'long-b-field-{index}.mp4', data, expected)
    reject_packet(folder, anchors, 'B field index exceeds reference list',
                  long_field(0, 6), long_field(1, 4))
    print('Long-term field parity and woven reference frames match known planes')


def check_mbaff_cycle(folder):
    cycle = ue(1)+'0'+se(-2)+se(1)+ue(1)+se(6)
    sps = bytes([77, 0x40, 30])+pack(ue(0)*2+cycle+ue(3)+'0'+ue(0)*2+'011001')
    pps = pack(ue(0)*2+'01'+ue(0)*3+'000'+ue(0)*3+'1001')
    prefix = nal(0x67, sps)+nal(0x68, pps)

    def pcm(n, value, marking='0'):
        header = ue(0)+ue(7)+ue(0)+f'{n%16:04b}0'
        header += (ue(0) if n == 0 else '')+se(0)*2+('00' if n == 0 else marking)
        header += se(0)+ue(1)+'0'+ue(25)
        block = bytes([value])*384
        return nal(0x65 if n == 0 else 0x41, pack(header)+block+pack(ue(25))+block+b'\x80')

    def direct(n, delta):
        header = ue(0)+ue(6)+ue(0)+f'{n%16:04b}0'+se(delta)+se(0)
        return nal(1, pack(header+'0000'+se(0)+ue(1)+ue(2)+'1'))

    # Two B pictures per interval, including when the four-bit frame number wraps.
    stream = prefix+pcm(0, 30)
    expected = bytes([30])*768
    for n in range(1, 18):
        value = 30+10*n
        stream += pcm(n, value)+direct(n+1, -2)+direct(n+1, 0)
        expected += bytes([value-5])*1536+bytes([value])*768
    compare_ordered_planes(folder / 'mbaff-cycle.mp4', stream, expected)
    reject_packet(folder, stream, 'duplicate MBAFF order count', direct(18, 0))

    def ops(*values):
        return '1'+''.join(map(ue, values))+ue(0)

    def long_skip(n, index):
        header = ue(0)+ue(5)+ue(0)+f'{n:04b}0'+se(0)*2
        header += '01'+ue(2)+ue(index)+ue(3)+'0'+se(0)+ue(1)
        return nal(0x41, pack(header+ue(2)+'1'))

    # Promote the IDR to long-term index 0. The P skip uses it while
    # evicting frame 1. Its motion now points to the last B list entry.
    first = prefix+pcm(0, 40)
    marked = first+pcm(1, 80, ops(4, 1, 3, 0, 0))+pcm(2, 120)
    anchor = marked+long_skip(3, 0)
    header = ue(0)+ue(6)+ue(0)+'01000'+se(0)*2+'01'+ue(2)+ue(0)+'00'+se(0)+ue(1)
    data = anchor+nal(1, pack(header+ue(2)+'1'))
    compare_ordered_planes(folder / 'mbaff-long.mp4', data,
                           b''.join(bytes([v])*768 for v in (40, 80, 120, 40, 40)))
    reject_packet(folder, marked, 'missing long-term MBAFF frame', long_skip(3, 1))
    reject_packet(folder, first, 'unallocated MBAFF long-term index', pcm(1, 80, ops(3, 0, 0)))
    reject_packet(folder, anchor, 'inactive temporal MBAFF reference', direct(4, 0))
