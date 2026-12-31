# Verifying H.264 output

The [recorded run](fate-h264.json) tests decoder source at commit `81e3ab2` with a fixed subset of 86 [FFmpeg FATE H.264 samples](https://fate-suite.ffmpeg.org/h264-conformance/). The sample list includes Baseline, Main, Extended, and High profiles, including interlaced Main and High profile inputs. It is a development corpus selected by filename, not a random sample of videos or the full FATE suite.

| Result | Streams | Frames credited |
| --- | ---: | ---: |
| Complete byte match and upstream checksum match | 86 | 6,297 |
| Rejected before successful completion | 0 | 0 |
| Successful exit with different output | 0 | 0 |

The [previous report](https://github.com/RattleNative/rattle-ffmpeg/blob/a9af0c5/docs/fate-h264.json) credited 79 streams and 6,005 frames. All 79 retained their decoded SHA-256 digests. The seven previously rejected inputs now contribute 292 frames to the default comparison.

| Newly passing inputs | Decoder coverage | Frames |
| --- | --- | ---: |
| CAMA3_Sand_E and CAMANL3_Sand_E | MBAFF temporal direct prediction with CABAC | 100 |
| CAMANL2_TOSHIBA_B and CVMANL2_TOSHIBA_B | MBAFF temporal direct prediction with CABAC and CAVLC | 180 |
| cama1_vtc_c, cama2_vtc_b, and cama3_vtc_b | Complementary fields followed by MBAFF frames | 12 |

Two handcrafted streams move a luma ramp three pixels in opposite directions. The two intervening B pictures require one- and two-pixel displacements. The test computes expected samples independently, including edge extension on both predictors. Two more streams weave distinct Y, U, and V values in both field orders and reuse the resulting frame for P prediction. Negative cases cover missing or repeated fields, mismatched frame numbers, backward field order, and a frame arriving before the second field.

A handcrafted Baseline stream selects an older reference and switches back to the default list across a picture order count wrap. The test checks every plane against known values and FFmpeg. It also rejects repeated and backward picture order counts, a frame number gap, an unavailable reference, and an anchor that precedes the latest displayed picture.

Twenty-six eight-frame x264 streams exercise both field orders. Main profile CABAC and High profile CAVLC and CABAC cover intra-only, P, spatial direct B, and temporal direct B pictures in separate runs. Two more temporal direct cases within this set use Main profile CAVLC. Four truncated High profile streams check that the decoder preserves the valid output prefix on stdout and leaves no partial output file. A handcrafted field pair checks that equal picture order counts preserve alternating rows. A bottom field with a lower count must fail.

A handcrafted B stream checks different luma and chroma denominators, an inferred luma weight, signed offsets, clipping, and both single-list and bidirectional prediction. Another fixture places two weighted P pictures before their IDR in display order. Four x264 fixtures exercise default and custom picture matrices in both entropy modes. Header traces verify that x264 emitted the scaling lists.

Two 35-frame fixtures check type 1 picture order across a frame number wrap. One signals zero deltas explicitly and the other infers them. Alternating spatial and temporal B fields must reproduce known values in all three planes. A malformed field pair repeats a picture order count through a negative delta. A separate two-slice PAFF test checks the decoded frame and rejects inconsistent picture order and an out-of-range slice start.

Two handcrafted streams use the same mixed picture with different reference flags. A subsequent P picture must copy the most recent reference. A separate field test assigns different sample values to each parity and checks the rounded B predictions of 121 and 141. Both FFmpeg and the native decoder must reproduce the expected planes. Seven malformed cases cover inconsistent headers, invalid field initialization, and truncated data.

The CAPCM streams exercise CABAC I_PCM blocks and end-of-sequence markers. A separate 16x16 fixture checks all 384 source bytes and rejects short planes, missing restart data, an invalid arithmetic offset, nonzero padding, and an end marker with extra payload.

## Additional coverage

The PAFF stream, `CVPA1_TOSHIBA_B.264`, contains 42 frames and 48 complementary field pairs. The decoder reconstructs all 90 pictures in display order, including leading P pictures and temporal direct B pictures. Two generated 19-frame streams check frame and field reference conversion with and without cropping across picture order count wraps. A six-frame test uses known sample levels to check rounded B prediction against both fields and frames. Five invalid or unsupported variants check field pairing, picture order, and rejection of spatial direct prediction in a full PAFF frame.

The two MBAFF streams `CVMA1_TOSHIBA_B` and `CVMANL1_TOSHIBA_B` start with two P pictures that follow the IDR in decode order and precede it in display order. Each ends with an end-of-stream NAL. A separate five-picture test checks the raw planes against known sample values for this ordering, a skipped top macroblock paired with a field-coded bottom macroblock, and a B picture averaging two references.

Six generated MBAFF inter streams cover both field orders, one to three consecutive B pictures, and enabled and disabled deblocking. The suite also rejects invalid display order, an oversized skip run, and a malformed end marker.

The MBAFF tests include a handcrafted checkerboard of frame and field pairs. The left macroblocks carry PCM row values. Horizontal prediction on the right must reproduce every row in all three planes. A second IDR checks that the decoder releases the previous frame before resetting its reference buffer. Generated x264 streams exercise both field orders, cropping, and filter settings. The tests check the encoded headers and verify that disabling FFmpeg's filter changes the cropped fixture.

The three original CAVLC field-coded inputs contain 82 fields. The harness compares 41 complete interlaced frames after weaving each field pair. An independent fixture uses chroma ramps to verify both directions of the quarter-row shift, vertical cropping, and plane order. Other tests exercise field pairing across frame number and picture order count wraps, IDR resets, and eight malformed or unsupported inputs.

Generated x264 streams exercise spatial and temporal direct prediction in both entropy modes with one to three consecutive B pictures, cropping, and IDR transitions. Header traces verify the prediction mode, all three CABAC initialization settings, and mid-row slice starts. Tests corrupt the second B slice and check that the decoder removes named outputs and emits no incomplete pictures to stdout.

A separate handcrafted stream uses constant reference levels of 40 and 201. Both FFmpeg and the native decoder must produce the exact sequence of levels 40, 121, 40, 201, 121, 201, 201. This checks rounded averaging, reference selection, display order, and the reference used by a subsequent P picture.

The generated tests also exercise both entropy modes with row-aligned slices, mid-row starts, and one macroblock per slice. Separate tests check the three filter modes and reject inconsistent slice headers without writing an incomplete picture.

## Reproduce the comparison

Build from the repository root using the README instructions. The first comparison downloads about 39 MiB of media and reference files into `build/fate`. The [manifest](../tests/fate-h264.sha256) pins both inputs and expected results by SHA-256. Subsequent runs verify the cache and can run offline.

```sh
./build.sh
python3 tests/check.py
python3 tests/test_fate_h264.py
python3 tests/fate_h264.py
```

The last command writes `build/fate-h264.json` and exits successfully only when all 86 streams pass. The legacy `--regression` flag runs the same strict comparison.

The `--extended` option writes `build/fate-h264-extended.json`. Both modes cover the same 86 inputs and produced identical reports.

## What counts as a pass

1. FFmpeg remuxes each complete Annex B stream into MP4 with stream copy. The native decoder reads that MP4 and writes raw YUV420p. A nonzero exit never earns a pass.
2. Local FFmpeg decodes the original elementary stream with frame passthrough. The harness checks each frame size and zero-seeded Adler-32 against FFmpeg n7.1's [upstream framecrc records](https://github.com/FFmpeg/FFmpeg/tree/n7.1/tests/ref/fate), using the [H.264 test definitions](https://github.com/FFmpeg/FFmpeg/blob/n7.1/tests/fate/h264.mak). Only the pixel payload is compared.
3. The native output must match the complete local reference byte for byte in the same order. The report includes a SHA-256 digest for each passing stream. The offline comparison tests inject a changed byte, wrong lengths, an incorrect local reference, and failed exits.

A rejected stream can emit earlier pictures to stdout. The harness checks whether those bytes form a prefix of the reference in display order and end on a frame boundary. The report counts matching frames for diagnostics only. Rejected streams earn no partial credit.

## Scope

This is a project-specific adapter for [FATE](https://ffmpeg.org/fate.html). It measures decoded pixel equality for these samples. It does not test timestamps, audio, seeking, metadata, CLI compatibility, or performance. The separate generated regression suite checks additional features, including packet timing and stream copy. No result here establishes full FFmpeg compatibility or formal [ITU-T H.264.1 conformance](https://www.itu.int/rec/T-REC-H.264.1/en).
