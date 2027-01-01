"""High profile syntax around independently encoded x264 4x4 slices."""
import os
import re
import subprocess

from avc_decode import command, compare_motion, compare_ordered_planes, nal, pack, reference, reject_packet, se, ue


def promote(stream, extension):
    # Preserve the slice NALs. Add the High profile 4:2:0 fields after SPS id 0.
    parts = re.split(b'\x00\x00\x00?\x01', stream)
    result = bytearray()
    for unit in parts[1:]:
        kind = unit[0] & 31
        if kind not in (7, 8):
            result.extend(b'\x00\x00\x00\x01' + unit)
            continue
        raw = unit[1:].replace(b'\x00\x00\x03', b'\x00\x00')
        bits = ''.join(f'{byte:08b}' for byte in raw).rstrip('0')
        if kind == 7:
            assert bits[24] == '1'
            bits = '0110010000000000' + bits[16:25] + ue(1) + ue(0)*2 + '00' + bits[25:]
        elif extension:
            # x264 psy=0 gives equal zero offsets for Cb and Cr.
            bits = bits[:-1] + '00' + se(0) + '1'
        result.extend(nal(unit[0], pack(bits)))
    return result


def check_high(folder):
    check_progressive_order(folder)
    check_single_pair(folder)
    check_scaling_lists(folder)
    check_interlaced(folder)
    for constrained in (0, 1):
        check_mbaff_slices(folder, constrained)
    check_prediction(folder)
    check_pipeline(folder)
    check_post_idr_slots(folder)
    check_preflight_limit(folder)
    check_preflight_byte_limit(folder)
    for mode in ('spatial', 'temporal'):
        for coder in (0, 1):
            check_inter8(folder, coder, 1, mode)
            check_inter8(folder, coder, 1, mode, weighted=1)
    check_residuals(folder, 0)
    check_residuals(folder, 1)
    for init in (0, 1):
        check_inter8(folder, 0, init)
    for init in (0, 1, 2):
        check_inter8(folder, 1, init)
    for cabac in (0, 1):
        stream = subprocess.check_output([
            'ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=s=128x80:r=6:d=1',
            '-c:v', 'libx264', '-qp', '24', '-profile:v', 'main', '-x264-params',
            f'threads=1:ref=1:bframes=0:psy=0:weightp=0:cabac={cabac}',
            '-f', 'h264', '-'], timeout=10)
        for extension in (False, True):
            path = folder / f'high-{cabac}-{extension}.mp4'
            compare_motion(path, promote(stream, extension), 6*128*80*3//2)
            data = path.read_bytes()
            assert data[data.index(b'avcC') + 5] == 100
    print('High profile 4x4 CAVLC and CABAC I/P frames match FFmpeg')

    # avcC carries one SPS and one PPS. Mutate the actual parameter sets,
    # leaving the container's profile and bit depth indications unchanged.
    config = data.index(b'avcC') + 4
    sps = config + 8
    pps_size = sps + int.from_bytes(data[sps-2:sps], 'big') + 1
    last = pps_size + 1 + int.from_bytes(data[pps_size:pps_size+2], 'big')
    assert data[sps+4] == 0xac and data[last] & 15 == 3
    for name, idx, mask in [
            ('chroma', sps+4, 0x10), ('luma-depth', sps+4, 8),
            ('chroma-depth', sps+4, 4), ('bypass', sps+4, 2),
            ('sequence-scaling', sps+4, 1),
            ('picture-scaling', last, 4), ('missing-offset', last, 2),
            ('missing-stop', last, 1)]:
        broken = bytearray(data)
        broken[idx] ^= mask
        bad = folder / f'high-{name}.mp4'
        bad.write_bytes(broken)
        result = subprocess.run(command(bad), capture_output=True, timeout=5)
        assert result.returncode == 1 and not result.stdout, name

    for cabac in (0, 1):
        for size, slices in [(32, 1), (32, 2), (128, 1)]:
            path = folder / f'high-x264-{cabac}-{size}-{slices}.mp4'
            result = subprocess.run([
                'ffmpeg', '-v', 'info', '-f', 'lavfi', '-i',
                f'testsrc2=s={size}x{size}:r=3:d=1', '-c:v', 'libx264', '-qp', '24',
                '-profile:v', 'high', '-x264-params',
                f'threads=1:keyint=1:8x8dct=1:cabac={cabac}:slices={slices}', path],
                check=True, capture_output=True, timeout=10)
            assert b'profile High,' in result.stderr
            fraction = re.search(rb'8x8 transform intra:([\d.]+)%', result.stderr)
            assert fraction and (float(fraction[1]) > 0) == (size == 128)
            actual = subprocess.check_output(command(path), timeout=10)
            assert len(actual) == 3*size*size*3//2 and actual == reference(path), path
        check_truncated8(folder, cabac)
    print('High profile transform flags and 8x8 residuals match x264 I slices')


def check_prediction(folder):
    # Three PCM neighbors put distinct gradients on both sides of the
    # bottom-right macroblock. No residual or deblocking can hide a mismatch.
    sps = bytes([100, 0, 30]) + pack(ue(0) + ue(1) + '1100' + ue(0) + ue(2) +
                                    ue(1) + '0' + ue(1)*2 + '11001')
    pps = pack(ue(0)*2 + '00' + ue(0)*3 + '000' + ue(0)*3 + '10010' + se(0) + '1')
    sets = nal(0x67, sps) + nal(0x68, pps)
    stream = bytearray(sets)
    for mode in range(9):
        header = ue(0) + ue(7) + ue(0) + '0000' + ue(mode) + '00' + se(0) + ue(1)
        body = bytearray()
        for mb in range(3):
            body.extend(pack(header + ue(25)))
            body.extend((j*37 + mb*53) % 256 for j in range(384))
            header = ''
        flags = ''
        for k in range(4):
            pred = 2 if k == 0 else mode if k == 3 else min(2, mode)
            flags += '1' if pred == mode else '0' + f'{mode - (mode > pred):03b}'
        body.extend(pack(ue(0) + '1' + flags + ue(0) + ue(3) + '1'))
        stream.extend(nal(0x65, body))
    compare_motion(folder / 'intra8-modes.mp4', stream, 9*32*32*3//2)
    print('All nine Intra8x8 predictions match FFmpeg with PCM neighbors')


def check_residuals(folder, cabac):
    # Cover all six inverse scale rows, cropped pictures and mid-row slices.
    for qp in (6, 19, 26, 33, 40, 47):
        path = folder / f'eight-{cabac}-{qp}.mp4'
        opts = f'threads=1:8x8dct=1:cabac={cabac}:keyint=1:slice-max-mbs=17'
        if qp == 26:
            opts += ':no-deblock=1'
        run = subprocess.run([
            'ffmpeg', '-v', 'info', '-f', 'lavfi', '-i', 'testsrc2=s=318x178:r=3:d=1',
            '-c:v', 'libx264', '-qp', str(qp), '-profile:v', 'high', '-x264-params',
            opts, path], capture_output=True, check=True, timeout=10)
        fraction = re.search(rb'8x8 transform intra:([\d.]+)%', run.stderr)
        assert fraction and float(fraction[1]) > 0, (cabac, qp)
        actual = subprocess.check_output(command(path), timeout=10)
        expected = reference(path)
        if actual != expected or len(expected) != 318*178*3*3//2:
            first = next((i for i, (a, b) in enumerate(zip(actual, expected)) if a != b), None)
            raise AssertionError((path.name, first, len(actual)))
    print(f'8x8 inverse scaling, cropping and slice boundaries match FFmpeg (CABAC={cabac})')


def check_inter8(folder, cabac, init, direct=None, weighted=0):
    path = folder / f'inter8-{cabac}-{init}-{direct}-{weighted}.mp4'
    opts = (f'threads=1:bframes=0:ref=2:weightp=0:8x8dct=1:cabac={cabac}:'
            f'cabac-idc={init}:keyint=10:scenecut=0:partitions=all')
    if direct:
        opts = opts.replace('bframes=0', f'bframes=2:b-adapt=0:b-pyramid=none:weightb={weighted}:direct={direct}')
    if init == 1:
        opts += ':slices=3'
    run = subprocess.run([
        'ffmpeg', '-v', 'info', '-f', 'lavfi', '-i', 'testsrc2=s=318x178:r=12:d=1',
        '-c:v', 'libx264', '-crf', '23', '-profile:v', 'high', '-x264-params',
        opts, path], capture_output=True, check=True, timeout=10)
    if direct:
        assert b'frame B:' in run.stderr
    fraction = re.search(rb'8x8 transform intra:.*inter:([\d.]+)%', run.stderr)
    assert fraction and float(fraction[1]) > 0, run.stderr
    actual = subprocess.check_output(command(path), timeout=10)
    expected = reference(path)
    if actual != expected or len(expected) != 318*178*12*3//2:
        first = next((i for i, (a, b) in enumerate(zip(actual, expected)) if a != b), None)
        raise AssertionError((path.name, first, len(actual)))
    print(f'High profile inter frames match FFmpeg (CABAC={cabac}, init={init}, direct={direct}, weightb={weighted})')


def check_truncated8(folder, cabac):
    # Shorten the final IDR inside its slice. Keep MP4 and NAL lengths
    # consistent so the entropy decoder sees the truncated payload.
    src = folder / f'high-x264-{cabac}-128-1.mp4'
    check_short_idr(src, folder / f'truncated8-{cabac}.mp4', 128*128*3//2)


def check_short_idr(src, bad, frame_size):
    data = bytearray(src.read_bytes())
    report = subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries',
                                      'packet=pos,size', '-of', 'csv=p=0', src], text=True)
    packets = report.splitlines()
    size, pos = map(int, packets[-1].split(','))
    entry = data.index(b'stsz', data.index(b'moov')) + 16 + (len(packets)-1)*4
    assert int.from_bytes(data[entry:entry+4], 'big') == size
    # Interlaced samples can start with a picture timing SEI.
    end = pos+size
    while pos+5 <= end and data[pos+4] & 31 == 6:
        pos += 4+int.from_bytes(data[pos:pos+4], 'big')
    assert pos+5 <= end and data[pos+4] & 31 == 5
    length = int.from_bytes(data[pos:pos+4], 'big')
    assert pos+4+length == end
    cut = length//2
    data[entry:entry+4] = (size-cut).to_bytes(4, 'big')
    data[pos:pos+4] = (length-cut).to_bytes(4, 'big')
    bad.write_bytes(data)
    result = subprocess.run(command(bad), capture_output=True, timeout=10)
    assert result.returncode == 1
    expected = reference(src)[:-frame_size]
    assert result.stdout == expected
    dest = bad.with_suffix('.yuv')
    result = subprocess.run(command(bad, dest), capture_output=True, timeout=10)
    assert result.returncode == 1 and not dest.exists()


def traced_decode(src, dest='-', *, parallel=True):
    result = subprocess.run(command(src, dest), capture_output=True, timeout=10,
                            env={**os.environ, 'RFFMPEG_TRACE_DECODE': '1'})
    if parallel:
        assert b'AVC preflight: reading samples' in result.stderr
    mode = b'parallel' if parallel else b'sequential'
    assert b'AVC decoder: ' + mode in result.stderr.splitlines(), result.stderr
    return result


def check_pipeline(folder):
    # Cross the in-flight limit and IDR boundaries with a cropped picture.
    for filtering in (0, 1):
        src = folder / f'pipeline-{filtering}.mp4'
        opts = ('threads=1:bframes=0:ref=3:weightp=2:8x8dct=1:cabac=1:'
                f'keyint=23:scenecut=0:no-deblock={1-filtering}')
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                        'testsrc2=s=382x254:r=48:d=1', '-c:v', 'libx264', '-crf', '20',
                        '-x264-params', opts, src], check=True, timeout=10)
        expected = reference(src)
        assert len(expected) == 382*254*48*3//2
        result = traced_decode(src)
        assert result.returncode == 0 and result.stdout == expected

    # Truncate an early reference inside the CABAC payload while preserving
    # the sample table and the following packets' file positions.
    report = subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries',
                                      'packet=pos,size', '-of', 'csv=p=0', src], text=True)
    size, pos = map(int, report.splitlines()[2].split(','))
    data = bytearray(src.read_bytes())
    assert int.from_bytes(data[pos:pos+4], 'big') == size-4 and data[pos+4] & 31 == 1
    # Changing stsz would shift subsequent NALs within the same MP4 chunk.
    # Fill the unused space with a length-prefixed filler_data NAL instead.
    cut = size//2
    while data[pos+cut-1] in (0, 3):
        cut += 1
    spare = size-cut
    assert spare >= 6
    data[pos:pos+4] = (cut-4).to_bytes(4, 'big')
    data[pos+cut:pos+size] = (spare-4).to_bytes(4, 'big') + b'\x0c' + b'\xff'*(spare-6) + b'\x80'
    bad = folder / 'pipeline-truncated.mp4'
    bad.write_bytes(data)
    dest = bad.with_suffix('.yuv')
    result = traced_decode(bad, dest)
    assert result.returncode == 1 and not dest.exists()
    print('Concurrent CABAC frames match FFmpeg and release waiters on a truncated reference')


def check_post_idr_slots(folder):
    src = folder / 'ref-skip.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                    'color=orange:s=160x128:r=8:d=1', '-c:v', 'libx264', '-profile:v', 'main',
                    '-qp', '24', '-x264-params',
                    'threads=1:ref=3:keyint=4:scenecut=0:bframes=0:weightp=0:cabac=1', src],
                   check=True, timeout=10)
    expected = reference(src)
    assert traced_decode(src).stdout == expected
    report = subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries',
                                      'packet=pos', '-of', 'csv=p=0', src], text=True)
    for index in (1, 5):
        # First P after the initial or second IDR. Declare two active refs
        # instead of one, consuming two alignment bits. P-skip uses only #0.
        data = bytearray(src.read_bytes())
        pos = int(report.splitlines()[index])+4
        header = ''.join(f'{b:08b}' for b in data[pos:pos+4])
        assert header[8:21] == ue(0)+ue(5)+ue(0)+'0001'+'1'+ue(0)
        assert header.endswith('1111')
        data[pos:pos+4] = pack(header[:20]+ue(1)+header[21:-2])
        changed = folder / f'extra-reference-{index}.mp4'
        changed.write_bytes(data)
        result = traced_decode(changed, parallel=False)
        assert result.returncode == 0 and result.stdout == expected == reference(changed)
    print('Unused reference slots after both IDRs select sequential decoding')


def check_preflight_limit(folder):
    src = folder / 'over-sample-limit.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=s=16x128:r=30',
                    '-frames:v', '2049', '-c:v', 'libx264', '-x264-params',
                    'threads=1:bframes=0:cabac=1:ref=1', src], check=True, timeout=10)
    result = traced_decode(src, parallel=False)
    assert b'AVC preflight: reading samples' not in result.stderr
    assert result.returncode == 0 and len(result.stdout) == 2049*16*128*3//2


def check_preflight_byte_limit(folder):
    # Keep four otherwise eligible video samples. Pad only the final sample
    # with a length-prefixed filler NAL so the selected payload straddles 32 MiB.
    small = folder / 'byte-limit-source.mp4'
    subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=s=16x128:r=30',
                    '-frames:v', '4', '-c:v', 'libx264', '-x264-params',
                    'threads=1:bframes=0:cabac=1:ref=1', small], check=True, timeout=10)
    data = bytearray(small.read_bytes())
    mdat = data.index(b'mdat') - 4
    moov = data.index(b'moov') - 4
    stsz = data.index(b'stsz', moov)
    assert int.from_bytes(data[mdat:mdat+4], 'big') == moov - mdat
    assert int.from_bytes(data[stsz+8:stsz+16], 'big') == 4
    last = stsz+16+3*4
    sample_size = int.from_bytes(data[last:last+4], 'big')
    expected = reference(small)
    for extra in (0, 1):
        payload = 32*1024*1024 + extra
        filler = payload - (moov-mdat-8)
        data[mdat:mdat+4] = (payload+8).to_bytes(4, 'big')
        data[last:last+4] = (sample_size+filler).to_bytes(4, 'big')
        padded = folder / f'byte-limit-{extra}.mp4'
        with padded.open('wb') as out:
            out.write(data[:moov])
            out.write((filler-4).to_bytes(4, 'big') + b'\x0c')
            out.write(b'\xff' * (filler-6))
            out.write(b'\x80')
            out.write(data[moov:])
        sizes = subprocess.check_output([
            'ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries',
            'packet=size', '-of', 'csv=p=0', padded], text=True, timeout=10)
        packets = [int(size) for size in sizes.splitlines()]
        assert len(packets) == 4 and sum(packets) == payload, packets
        result = traced_decode(padded, parallel=extra == 0)
        if extra:
            assert b'AVC preflight: reading samples' not in result.stderr
        assert result.returncode == 0 and result.stdout == expected


def check_scaling_lists(folder):
    # x264 writes these lists in the PPS. Verify the encoder kept the request.
    custom = ','.join(str(8+i) for i in range(16))
    for cabac in (0, 1):
        for label, option in [('default', 'cqm=jvt'), ('custom', 'cqm4iy='+custom)]:
            path = folder / f'scaling-{label}-{cabac}.mp4'
            subprocess.run([
                'ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=s=128x80:r=8:d=1',
                '-c:v', 'libx264', '-qp', '23', '-profile:v', 'high', '-x264-params',
                f'threads=1:ref=2:bframes=0:weightp=0:psy=0:8x8dct=1:cabac={cabac}:{option}',
                path], check=True, timeout=10)
            trace = subprocess.run(['ffmpeg', '-v', 'info', '-i', path, '-c', 'copy',
                                    '-bsf:v', 'trace_headers', '-f', 'null', '-'],
                                   capture_output=True, text=True, check=True, timeout=10).stderr
            assert re.search(r'pic_scaling_matrix_present_flag\s+1 = 1', trace), label
            if label == 'custom':
                assert 'delta_scale[15]' in trace
            expected = reference(path)
            assert len(expected) == 8*128*80*3//2
            assert subprocess.check_output(command(path), timeout=10) == expected, (label, cabac)
    print('High profile default and custom picture scaling lists match FFmpeg')


def check_interlaced(folder):
    for profile, cabac in [('main', 0), ('main', 1), ('high', 0), ('high', 1)]:
        for order in ('tff', 'bff'):
            for mode in ('intra', 'forward', 'spatial', 'temporal'):
                if profile == 'main' and not cabac and mode != 'temporal':
                    continue
                direct = mode in ('spatial', 'temporal')
                path = folder / f'mbaff-{profile}-{cabac}-{order}-{mode}.mp4'
                intra = mode == 'intra'
                high = profile == 'high'
                init = 2 if order == 'bff' else 1
                params = (f'threads=1:ref=2:keyint={1 if intra else 24}:scenecut=0:'
                          f'8x8dct={int(high)}:cabac={cabac}:cabac-idc={init}:{order}=1:'
                          f'weightp=0:weightb=0:bframes={2 if direct else 0}:'
                          f'b-pyramid=none:b-adapt=0:direct={mode if direct else "spatial"}')
                subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                                'testsrc2=s=192x108:r=16:d=1', '-vf',
                                f'interlace=scan={order}:lowpass=off', '-c:v', 'libx264',
                                '-profile:v', profile, '-x264-params', params, path],
                               check=True, timeout=15)
                trace = subprocess.run(['ffmpeg', '-v', 'info', '-i', path, '-c', 'copy',
                                        '-bsf:v', 'trace_headers', '-f', 'null', '-'],
                                       check=True, capture_output=True, text=True, timeout=15).stderr
                for key, values in [
                        ('profile_idc', {100 if high else 77}),
                        ('entropy_coding_mode_flag', {cabac}),
                        ('mb_adaptive_frame_field_flag', {1}),
                        ('field_pic_flag', {0}),
                        ('delta_pic_order_cnt_bottom', {1 if order == 'tff' else -1}),
                        ('cabac_init_idc', {init} if cabac and not intra else set()),
                        ('direct_spatial_mv_pred_flag', {int(mode == 'spatial')} if direct else set())]:
                    actual = {int(row.split()[-1]) for row in trace.splitlines() if f' {key} ' in row}
                    assert actual == values, (path.name, key, actual)
                frame_size = 192*108*3//2
                expected = reference(path)
                assert len(expected) == 8*frame_size
                assert subprocess.check_output(command(path), timeout=10) == expected, path.name
                if high and intra:
                    check_short_idr(path, folder / f'short-{path.name}', frame_size)
    print('MBAFF intra, P, spatial B, and temporal B pictures match FFmpeg in both field orders')


def check_mbaff_slices(folder, constrained):
    for cabac in (0, 1):
        path = folder / f'mbaff-slices-{cabac}-{constrained}.mp4'
        params = (f'threads=1:ref=2:keyint=24:scenecut=0:cabac={cabac}:tff=1:'
                  'weightp=0:weightb=0:bframes=2:b-pyramid=none:b-adapt=0:direct=temporal:slices=4:'
                  f'constrained-intra={constrained}')
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                        'testsrc2=s=192x108:r=16:d=1', '-vf', 'interlace=scan=tff:lowpass=off',
                        '-c:v', 'libx264', '-profile:v', 'main', '-x264-params', params, path],
                       check=True, timeout=15)
        trace = subprocess.run(['ffmpeg', '-v', 'info', '-i', path, '-c', 'copy',
                                '-bsf:v', 'trace_headers', '-f', 'null', '-'],
                               check=True, capture_output=True, text=True, timeout=15).stderr
        starts = [int(row.split()[-1]) for row in trace.splitlines() if ' first_mb_in_slice ' in row]
        assert starts == [0, 12, 24, 36]*8
        flags = {int(row.split()[-1]) for row in trace.splitlines() if ' constrained_intra_pred_flag ' in row}
        assert flags == {constrained}
        expected = reference(path)
        assert len(expected) == 8*192*108*3//2
        assert subprocess.check_output(command(path), timeout=10) == expected, path.name

        # Move the second IDR slice one pair into the row without changing its header length.
        data = bytearray(path.read_bytes())
        pos = data.index(b'mdat') + 4
        while data[pos+4] & 31 != 5:
            pos += 4+int.from_bytes(data[pos:pos+4], 'big')
        pos += 4+int.from_bytes(data[pos:pos+4], 'big')
        assert data[pos+4] & 31 == 5 and data[pos+5] >> 1 == 13
        data[pos+5] ^= 6
        bad = folder / f'misaligned-{path.name}'
        bad.write_bytes(data)
        result = subprocess.run(command(bad), capture_output=True, timeout=10)
        assert result.returncode == 1 and not result.stdout


def check_progressive_order(folder):
    # High profile frame slices may explicitly signal equal field order.
    sps = bytes([100, 0, 30])+pack(ue(0)+ue(1)+ue(0)*2+'00'+ue(0)*3+ue(2)+'0'+ue(0)*2+'11001')
    pps = pack(ue(0)*2+'01'+ue(0)*3+'000'+ue(0)*3+'1001')
    prefix = nal(0x67, sps)+nal(0x68, pps)

    def pcm(n, value, delta=0):
        header = ue(0)+ue(7)+ue(0)+f'{n:04b}'+(ue(0) if n == 0 else '')
        header += f'{4*n:04b}'+se(delta)+('00' if n == 0 else '0')+se(0)+ue(1)+ue(25)
        return nal(0x65 if n == 0 else 0x41, pack(header)+bytes([value])*384+b'\x80')

    def direct(delta, spatial=1):
        header = ue(0)+ue(6)+ue(0)+'00100010'+se(delta)
        return nal(1, pack(header+f'{spatial}000'+se(0)+ue(1)+ue(1)+'1'))

    first = prefix+pcm(0, 40)
    anchors = first+pcm(1, 200)
    compare_ordered_planes(folder / 'high-equal-order.mp4', anchors+direct(0),
                           b''.join(bytes([v])*384 for v in (40, 120, 200)))
    for delta in (-1, 1):
        reject_packet(folder, first, 'unequal progressive High anchor order', pcm(1, 200, delta))
        reject_packet(folder, anchors, 'unequal progressive High B order', direct(delta))

    # With only one reference slot the earlier anchor has already left
    # the buffer. Both B lists select the picture with value 200.
    single_sps = bytes([100, 0, 30])+pack(ue(0)+ue(1)+ue(0)*2+'00'+ue(0)*3+ue(1)+'0'+ue(0)*2+'11001')
    single = nal(0x67, single_sps)+nal(0x68, pps)+pcm(0, 40)+pcm(1, 200)
    for spatial in (0, 1):
        compare_ordered_planes(folder / f'high-single-{spatial}.mp4', single+direct(0, spatial),
                               bytes([40])*384+bytes([200])*768)
    reject_packet(folder, single+direct(0), 'duplicate single-reference B order', direct(0))


def check_single_pair(folder):
    sps = bytes([100, 0, 30])+pack(ue(0)+ue(1)+ue(0)*2+'00'+ue(0)*3+ue(1)+'0'+ue(0)*2+'001001')
    pps = pack(ue(0)*2+'00'+ue(0)*3+'000'+ue(0)*3+'1001')
    prefix = nal(0x67, sps)+nal(0x68, pps)

    def pcm(n, bottom, value, delta=0):
        idr = n == 0 and not bottom
        header = ue(0)+ue(7)+ue(0)+f'{n:04b}1{bottom}'+(ue(0) if idr else '')
        header += f'{3*n+delta:04b}'+('00' if idr else '0')+se(0)+ue(1)+ue(25)
        return nal(0x65 if idr else 0x41, pack(header)+bytes([value])*384+b'\x80')

    def direct(bottom, poc):
        header = ue(0)+ue(6)+ue(0)+f'00101{bottom}{poc:04b}'
        return nal(1, pack(header+'0000'+se(0)+ue(1)+ue(1)+'1'))

    def rows(a, b):
        return b''.join((bytes([a])*s+bytes([b])*s)*s for s in (16, 8, 8))

    start = prefix+pcm(0, 0, 40)+pcm(0, 1, 80)+pcm(1, 0, 120)
    anchors = start+pcm(1, 1, 160)
    data = anchors+direct(0, 1)+direct(1, 1)+direct(0, 2)+direct(1, 2)
    compare_ordered_planes(folder / 'high-single-pair.mp4', data,
                           rows(40, 80)+rows(140, 140)*2+rows(120, 160))
    reject_packet(folder, anchors+direct(0, 1), 'duplicate B field parity', direct(0, 1))
    reject_packet(folder, start+pcm(1, 1, 160, 1), 'unequal single-pair reference order',
                  direct(0, 1), direct(1, 1))
