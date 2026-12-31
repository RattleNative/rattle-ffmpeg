# Verifying H.264 output

The [recorded run](fate-h264.json) tests decoder source at commit `3892de0` with a fixed subset of 42 [FFmpeg FATE H.264 samples](https://fate-suite.ffmpeg.org/h264-conformance/). The sample list includes Baseline, Main, Extended, and interlaced inputs. It is a development corpus selected by filename, not a random sample of videos or the full FATE suite.

| Result | Streams | Frames credited |
| --- | ---: | ---: |
| Complete byte match and upstream checksum match | 42 | 4,060 |
| Rejected before successful completion | 0 | 0 |
| Successful exit with different output | 0 | 0 |

All 40 decoded SHA-256 digests from [the previous run](https://github.com/RattleNative/rattle-ffmpeg/blob/c57822f/docs/fate-h264.json) match. CABAST3_Sony_E.jsv and CABASTBR3_Sony_B.jsv add 25 frames each. They exercise mixed CABAC slice types and reference picture ordering.

High profile coverage comes from [separate generated tests](../tests/high_profile.py). They wrap x264 I/P slices with High profile parameter sets, compare single and multi-slice x264 High IDRs with FFmpeg and check rejection of unsupported transforms and malformed parameters.

The CAPCM streams exercise CABAC I_PCM blocks and end-of-sequence markers. A separate 16x16 fixture checks all 384 source bytes and rejects short planes, missing restart data, an invalid arithmetic offset, nonzero padding, and an end marker with extra payload.

## Additional coverage

The PAFF stream, `CVPA1_TOSHIBA_B.264`, contains 42 frames and 48 complementary field pairs. The decoder reconstructs all 90 pictures in display order, including leading P pictures and temporal direct B pictures. Two generated 19-frame streams check frame and field reference conversion with and without cropping across picture order count wraps. A six-frame test uses known sample levels to check rounded B prediction against both fields and frames. Five invalid or unsupported variants check field pairing, picture order, and spatial direct rejection.

The two MBAFF streams `CVMA1_TOSHIBA_B` and `CVMANL1_TOSHIBA_B` start with two P pictures that follow the IDR in decode order and precede it in display order. Each ends with an end-of-stream NAL. A separate five-picture test checks the raw planes against known sample values for this ordering, a skipped top macroblock paired with a field-coded bottom macroblock, and a B picture averaging two references.

Six generated MBAFF inter streams cover both field orders, one to three consecutive B pictures, and enabled and disabled deblocking. The suite also rejects invalid display order, unsupported temporal direct prediction, an oversized skip run, and a malformed end marker.

The MBAFF tests include a handcrafted checkerboard of frame and field pairs. The left macroblocks carry PCM row values. Horizontal prediction on the right must reproduce every row in all three planes. A second IDR checks that the decoder releases the previous frame before resetting its reference buffer. Generated x264 streams exercise both field orders, cropping, and filter settings. The tests check the encoded headers and verify that disabling FFmpeg's filter changes the cropped fixture.

The three field-coded inputs contain 82 fields. The harness compares 41 complete interlaced frames after weaving each field pair. An independent fixture uses chroma ramps to verify both directions of the quarter-row shift, vertical cropping, and plane order. Other tests exercise field pairing across frame number and picture order count wraps, IDR resets, and eight malformed or unsupported inputs.

Generated x264 streams exercise spatial and temporal direct prediction in both entropy modes with one to three consecutive B pictures, cropping, and IDR transitions. Header traces verify the prediction mode, all three CABAC initialization settings, and mid-row slice starts. Tests corrupt the second B slice and check that the decoder removes named outputs and emits no incomplete pictures to stdout.

A separate handcrafted stream uses constant reference levels of 40 and 201. Both FFmpeg and the native decoder must produce the exact sequence of levels 40, 121, 40, 201, 121, 201, 201. This checks rounded averaging, reference selection, display order, and the reference used by a subsequent P picture.

The generated tests also exercise both entropy modes with row-aligned slices, mid-row starts, and one macroblock per slice. Separate tests check the three filter modes and reject inconsistent slice headers without writing an incomplete picture.

## Reproduce the comparison

Build from the repository root using the README instructions. The first comparison downloads about 18 MiB of media plus reference files into `build/fate`. The [manifest](../tests/fate-h264.sha256) pins both inputs and expected results by SHA-256. Subsequent runs verify the cache and can run offline.

```sh
./build.sh
python3 tests/check.py
python3 tests/test_fate_h264.py
python3 tests/fate_h264.py
```

The last command writes `build/fate-h264.json` and exits successfully only when all 42 streams pass. The legacy `--regression` flag runs the same strict comparison.

## Extended comparison

Run `python3 tests/fate_h264.py --extended` to include the [additional field-coded input](../tests/fate-h264-extra.sha256) evaluated during this expansion. The command writes `build/fate-h264-extended.json` separately. It applies the same checks and currently exits with status 1 because 42 of 43 streams pass.

| Rejected input | Matching frames before rejection | Feature to investigate |
| --- | ---: | --- |
| CABREF3_Sand_D.264 | 0 of 50 | Field-coded CABAC pictures |

This input remains outside the default regression set. The extended comparison checks local FFmpeg against upstream checksums even when the native decoder emits no frames.

## What counts as a pass

1. FFmpeg remuxes each complete Annex B stream into MP4 with stream copy. The native decoder reads that MP4 and writes raw YUV420p. A nonzero exit never earns a pass.
2. Local FFmpeg decodes the original elementary stream with frame passthrough. The harness checks each frame size and zero-seeded Adler-32 against FFmpeg n7.1's [upstream framecrc records](https://github.com/FFmpeg/FFmpeg/tree/n7.1/tests/ref/fate), using the [H.264 test definitions](https://github.com/FFmpeg/FFmpeg/blob/n7.1/tests/fate/h264.mak). Only the pixel payload is compared.
3. The native output must match the complete local reference byte for byte in the same order. The report includes a SHA-256 digest for each passing stream. The offline comparison tests inject a changed byte, wrong lengths, an incorrect local reference, and failed exits.

A rejected stream can emit earlier pictures to stdout. The harness checks whether those bytes form a prefix of the reference in display order and end on a frame boundary. The report counts matching frames for diagnostics only. Rejected streams earn no partial credit.

## Scope

This is a project-specific adapter for [FATE](https://ffmpeg.org/fate.html). It measures decoded pixel equality for these samples. It does not test timestamps, audio, seeking, metadata, CLI compatibility, or performance. The separate generated regression suite checks additional features, including packet timing and stream copy. No result here establishes full FFmpeg compatibility or formal [ITU-T H.264.1 conformance](https://www.itu.int/rec/T-REC-H.264.1/en).
