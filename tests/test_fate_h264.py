"""Offline negative controls for the FATE comparison harness."""
from pathlib import Path
from subprocess import CompletedProcess
import tempfile
import unittest
from unittest.mock import patch
import zlib

import fate_h264 as fate


class ManifestTest(unittest.TestCase):
    def test_upstream_paths(self):
        for sample, source, case in [
                ('MR1_BT_A.h264', 'MR1_BT_A.h264', 'mr1_bt_a'),
                ('cama1_vtc_c.avc', 'cama1_vtc_c.avc', 'cama1_vtc_c'),
                ('CVWP2_TOSHIBA_E.264', 'CVWP2_TOSHIBA_E.264', 'cvwp2_toshiba_e'),
                ('test8b43.264', 'FRext/test8b43.264', 'frext-alphaconformanceg'),
                ('freh10.264', 'FRext/freh10.264', 'frext-bcrm_freh10'),
                ('freh11.264', 'FRext/freh11.264', 'frext-brcm_freh11'),
                ('FRExt3_Panasonic.avc', 'FRext/FRExt3_Panasonic.avc', 'frext-frext3_panasonic_d'),
                ('HCAFR1_HHI.264', 'FRext/HCAFR1_HHI.264', 'frext-hcafr1_hhi_c'),
                ('HPCAFL_BRCM_C.264', 'FRext/HPCAFL_BRCM_C.264', 'frext-hpcafl_bcrm_c'),
                ('Freh1_B.264', 'FRext/Freh1_B.264', 'frext-freh1_b'),
                ('FREXT02_JVC_C.264', 'FRext/FREXT02_JVC_C.264', 'frext-frext02_jvc_c')]:
            self.assertEqual(fate.upstream_url(sample), fate.BASE+source)
            self.assertEqual(fate.upstream_url(sample+'.crc'), fate.REF+case)

    def test_motion_stream_paths(self):
        cases = {f'camp_mot_{mode}0_full.26l': f'cabac_mot_{mode}0_full'
                 for mode in ('fld', 'frm', 'mbaff', 'picaff')}
        cases.update({f'cvmp_mot_{mode}0_full_B.26l': f'cavlc_mot_{mode}0_full_b'
                      for mode in ('fld', 'frm', 'mbaff', 'picaff')})
        for sample in ('CAMP_MOT_MBAFF_L30.26l', 'CAMP_MOT_MBAFF_L31.26l',
                       'CVMP_MOT_FLD_L30_B.26l', 'CVMP_MOT_FRM_L31_B.26l'):
            cases[sample] = Path(sample).stem.lower()
        for sample, case in cases.items():
            with self.subTest(sample=sample):
                self.assertEqual(fate.upstream_url(sample), fate.BASE+sample)
                self.assertEqual(fate.upstream_url(sample+'.crc'), fate.REF+case)
                digest = 'a'*64
                pair = f'{digest} {sample}\n{digest} {sample}.crc'
                self.assertEqual(len(fate.parse_manifest(pair)), 2)

    def test_default_manifest(self):
        manifest = Path(__file__).with_name('fate-h264.sha256').read_text()
        names = [name for _, name in fate.parse_manifest(manifest)]
        self.assertIn('cama1_vtc_c.avc', names)
        self.assertIn('MR9_BT_B.h264', names)
        self.assertIn('HPCAFL_BRCM_C.264', names)
        self.assertGreaterEqual(len(names)//2, 151)
        self.assertEqual(sum(name.endswith('.26l') for name in names), 12)
        self.assertEqual(names, sorted(names))

    def test_extended_manifest_is_disjoint(self):
        root = Path(__file__).parent
        default = (root / 'fate-h264.sha256').read_text()
        extra = (root / 'fate-h264-extra.sha256').read_text()
        additions = fate.parse_manifest(extra) if extra else []
        self.assertEqual(fate.parse_manifest(default+extra), fate.parse_manifest(default)+additions)

    def test_manifest_pairs(self):
        digest = 'a'*64
        sample = f'{digest} sample.264'
        crc = sample+'.crc'
        pair = sample+'\n'+crc
        self.assertEqual(fate.parse_manifest(pair), [(digest, 'sample.264'), (digest, 'sample.264.crc')])
        for text in ('', sample, crc, pair+'\n'+sample, pair+'\n'+crc,
                     pair.replace('sample', '../sample'), pair.replace(digest, 'bad')):
            with self.subTest(text=text), self.assertRaises(ValueError):
                fate.parse_manifest(text)


class ComparisonTest(unittest.TestCase):
    def compare(self, output, code=0, oracle=b'abcdef', name='sample.264', frames=(b'abcdef',)):
        with tempfile.TemporaryDirectory() as location:
            root = Path(location)
            rows = [f'0, {i}, {i}, 1, {len(frame)}, {zlib.adler32(frame, 0):#x}\n'
                    for i, frame in enumerate(frames)]
            (root / (name+'.crc')).write_text(''.join(rows))
            with patch.object(fate, 'CACHE', root), \
                 patch.object(fate.subprocess, 'run', side_effect=[
                     CompletedProcess([], 0), CompletedProcess([], code, output)]), \
                 patch.object(fate.subprocess, 'check_output', return_value=oracle):
                return fate.compare(name, root)

    def test_reordered_reference_prefix_never_passes(self):
        frames = [bytes([i])*6 for i in range(7)]
        prefix = frames[0] + frames[3] + frames[6]

        def check(data, code):
            return self.compare(data, code, b''.join(frames), 'CABACI3_Sony_B.jsv', frames)

        self.assertEqual(check(frames[0], 1)['status'], 'rejected')
        self.assertEqual(check(prefix, 1)['status'], 'mismatch')
        self.assertEqual(check(prefix, 0)['status'], 'mismatch')
        self.assertEqual(check(prefix[:-1]+b'x', 1)['status'], 'mismatch')

    def test_one_byte_difference(self):
        result = self.compare(b'abcDef')
        self.assertEqual(result['status'], 'mismatch')
        self.assertEqual(result['first_byte'], 3)

    def test_wrong_length(self):
        for output in [b'', b'abcde', b'abcdefg']:
            self.assertEqual(self.compare(output)['status'], 'mismatch')

    def test_local_agreement_cannot_override_upstream(self):
        self.assertEqual(self.compare(b'abcDef', oracle=b'abcDef')['status'], 'oracle-mismatch')

    def test_empty_oracle_never_passes(self):
        for frames in ((), (b'',)):
            with self.subTest(frames=frames), self.assertRaises(ValueError):
                self.compare(b'', oracle=b'', frames=frames)

    def test_rejection_cannot_hide_an_oracle_error(self):
        self.assertEqual(self.compare(b'', 1)['status'], 'rejected')
        self.assertEqual(self.compare(b'', 1, oracle=b'wrong')['status'], 'oracle-mismatch')

    def test_exit_status_matters(self):
        self.assertEqual(self.compare(b'abcdef')['status'], 'pass')
        self.assertEqual(self.compare(b'abcdef', 1)['status'], 'rejected')
        self.assertEqual(self.compare(b'abcdef', -1)['status'], 'error')


if __name__ == '__main__':
    unittest.main()
