# Verifying H.264 output

The [recorded run](fate-h264.json) tests decoder source at commit `c20cbd5` with a fixed subset of 151 [FFmpeg FATE H.264 samples](https://fate-suite.ffmpeg.org/h264-conformance/). The sample list includes Baseline, Main, Extended, and High profiles, including interlaced Main, Extended, and High profile inputs. It is a development corpus selected by filename, not a random sample of videos or the full FATE suite.

| Result | Streams | Frames credited |
| --- | ---: | ---: |
| Complete byte match and upstream checksum match | 151 | 16,182 |
| Rejected before successful completion | 0 | 0 |
| Successful exit with different output | 0 | 0 |

The [previous report](https://github.com/RattleNative/rattle-ffmpeg/blob/888a798/docs/fate-h264.json) credited 126 streams and 12,279 frames. All 126 retained their decoded SHA-256 digests. The 25 additional FRext streams contribute 3,903 frames. The harness uses the case names in [FFmpeg n7.1's H.264 test definitions](https://github.com/FFmpeg/FFmpeg/blob/n7.1/tests/fate/h264.mak), including spelling differences between sample filenames and checksum records.

High profile fixtures check explicit zero field order deltas and reject nonzero deltas in progressive pictures. With one retained frame, spatial and temporal direct B pictures must reproduce the newer anchor value of 200. With one retained field pair, the two reference lists select opposite parities. The expected B fields average 120 and 160 to 140. Negative tests cover duplicate picture order, repeated field parity, and unequal reference field order.

The two Motorola PAFF streams signal a one-tick difference between the fields of a full frame. The CABAC stream uses temporal direct prediction and the CAVLC stream uses spatial direct prediction. Handcrafted fixtures check that spatial prediction rounds the average of 40 and 201 to 121 with either a future frame or a future field pair. The decoder rejects inconsistent offsets across slices and offsets outside the supported range.

A 52-frame fixture inserts two B pictures between consecutive anchors across a four-bit frame number wrap. Every B picture must equal the midpoint of its anchors. A second fixture promotes the IDR to long-term index 0, evicts a newer short-term frame, and checks temporal prediction against sample values 40, 80, 120, 40, and 40 in display order. Negative cases cover a duplicate picture order count, an unallocated long-term index, a missing long-term reference, and an inactive temporal reference.

A handcrafted stream switches from a frame to two P fields and back. Every plane must retain the original alternating rows. A second fixture increases each future sample by 40. Temporal direct B fields must produce the midpoint, an increase of 20, both with and without vertical cropping. Rejection tests cover missing or repeated fields, interrupted pairs, and a direct prediction target evicted from a two-frame buffer. The test first verifies all reference pictures through the eviction against known samples.

A generated B field test starts with identical reference lists. Swapping the first two entries of list 1 makes both output fields average 120 and 160, producing 140. After another short-term pair arrives, the lists differ and the expected field values are 160 and 190. Two more fixtures explicitly select the long-term fields at list positions 4 and 5. The decoder must reject position 6 and unsupported spatial direct prediction.

A handcrafted stream assigns sample values 40 and 80 to the two IDR fields and 120 and 160 to the next pair. After promotion of the IDR pair, a field lookup of long-term picture number 0 must produce rows of 80 and 40. A frame lookup of index 0 must restore rows of 40 and 80. A separate short-term lookup must produce 160 in both fields. Rejection tests cover incomplete and mismatched promotions, missing long-term references, and a short-term field distance of 65,537 that could collide with a long-term identifier.

Four x264 fixtures combine CAVLC and CABAC with constrained intra prediction enabled and disabled. Each contains eight MBAFF frames. Header checks confirm that each frame starts its slices at macroblock pair addresses 0, 12, 24, and 36. The decoder must reproduce every output byte. Changing the second IDR slice address to 13 must fail before any frame is emitted.

A Baseline fixture places non-reference P pictures on both sides of a picture order count wrap. The first selects an older reference. A Main profile fixture uses two constant anchors with sample values 40 and 200. Their reference B picture has value 120. Two more B pictures use it on opposite lists to produce 80 and 160. Explicit list changes select the original anchors and produce 120 in both positions. Tests reject missing list entries, duplicate order counts, an invalid frame number, and unsupported temporal prediction in this mode.

A CABAC fixture alternates rows of 40 and 60 in all three planes. It verifies leading P fields, a leading full frame, and a reference frame against FFmpeg and known samples. Negative cases cover an incomplete pair and a truncated frame.

A five-picture fixture switches between two PPS IDs, replaces the inactive set, and checks that skipped blocks retain the original IDR pixels. Reference tests use distinct constant planes to verify long-term list selection, sliding eviction, and resets. A two-slice picture removes a reference that both slices still need. Inconsistent commands, missing references, and prediction from a frame number gap must fail.

Two 19-picture streams use only two reference slots. Their frame numbers wrap at 16 while pictures arrive out of display order. One stream wraps the type 0 picture order count. The other uses alternating positive and negative offsets in a type 1 cycle. Both must reproduce the same ordered sequence of known pixel values.

CVMAQP3_Sony_D exposed an ordering error. The decoder emitted the second reference picture before the intervening B pictures. It now retains both pending references and selects the motion vectors from the nearest future picture. Two luma ramp tests insert a later PCM reference before the intervening B pictures and check every output plane.

Constrained intra prediction tests toggle the PPS flag while keeping the slice data identical. An intra block next to a skipped block must use neutral samples when the flag is set. The tests cover 4x4 and 16x16 luma prediction, both chroma planes, and rejection of horizontal prediction without an eligible left neighbor. Four x264 fixtures compare Baseline and High profiles with one or three CAVLC slices per picture.

Two handcrafted streams move a luma ramp three pixels in opposite directions. The two intervening B pictures require one- and two-pixel displacements. The test computes expected samples independently, including edge extension on both predictors. Two more streams weave distinct Y, U, and V values in both field orders and reuse the resulting frame for P prediction. Negative cases cover missing or repeated fields, mismatched frame numbers, backward field order, and a frame arriving before the second field.

A handcrafted Baseline stream selects an older reference and switches back to the default list across a picture order count wrap. The test checks every plane against known values and FFmpeg. It also rejects repeated and backward picture order counts, a frame number gap, an unavailable reference, and an anchor that precedes the latest displayed picture.

Twenty-six eight-frame x264 streams exercise both field orders. Main profile CABAC and High profile CAVLC and CABAC cover intra-only, P, spatial direct B, and temporal direct B pictures in separate runs. Two more temporal direct cases within this set use Main profile CAVLC. Four truncated High profile streams check that the decoder preserves the valid output prefix on stdout and leaves no partial output file. A handcrafted field pair checks that equal picture order counts preserve alternating rows. A bottom field with a lower count must fail.

A handcrafted B stream checks different luma and chroma denominators, an inferred luma weight, signed offsets, clipping, and both single-list and bidirectional prediction. Another fixture places two weighted P pictures before their IDR in display order. Four x264 fixtures exercise default and custom picture matrices in both entropy modes. Header traces verify that x264 emitted the scaling lists.

Two 35-frame fixtures check type 1 picture order across a frame number wrap. One signals zero deltas explicitly and the other infers them. Alternating spatial and temporal B fields must reproduce known values in all three planes. A malformed field pair repeats a picture order count through a negative delta. A separate two-slice PAFF test checks the decoded frame and rejects inconsistent picture order and an out-of-range slice start.

Two handcrafted streams use the same mixed picture with different reference flags. A subsequent P picture must copy the most recent reference. A separate field test assigns different sample values to each parity and checks the rounded B predictions of 121 and 141. Both FFmpeg and the native decoder must reproduce the expected planes. Seven malformed cases cover inconsistent headers, invalid field initialization, and truncated data.

The CAPCM streams exercise CABAC I_PCM blocks and end-of-sequence markers. A separate 16x16 fixture checks all 384 source bytes and rejects short planes, missing restart data, an invalid arithmetic offset, nonzero padding, and an end marker with extra payload.

## Additional coverage

The PAFF stream, `CVPA1_TOSHIBA_B.264`, contains 42 frames and 48 complementary field pairs. The decoder reconstructs all 90 pictures in display order, including leading P pictures and temporal direct B pictures. Two generated 19-frame streams check frame and field reference conversion with and without cropping across picture order count wraps. A six-frame test uses known sample levels to check rounded B prediction against both fields and frames. Negative cases cover incomplete field pairs, duplicate picture order counts, and B pictures outside the anchor interval.

The two MBAFF streams `CVMA1_TOSHIBA_B` and `CVMANL1_TOSHIBA_B` start with two P pictures that follow the IDR in decode order and precede it in display order. Each ends with an end-of-stream NAL. A separate five-picture test checks the raw planes against known sample values for this ordering, a skipped top macroblock paired with a field-coded bottom macroblock, and a B picture averaging two references.

Six generated MBAFF inter streams cover both field orders, one to three consecutive B pictures, and enabled and disabled deblocking. The suite also rejects invalid display order, an oversized skip run, and a malformed end marker.

The MBAFF tests include a handcrafted checkerboard of frame and field pairs. The left macroblocks carry PCM row values. Horizontal prediction on the right must reproduce every row in all three planes. A second IDR checks that the decoder releases the previous frame before resetting its reference buffer. Generated x264 streams exercise both field orders, cropping, and filter settings. The tests check the encoded headers and verify that disabling FFmpeg's filter changes the cropped fixture.

The three original CAVLC field-coded inputs contain 82 fields. The harness compares 41 complete interlaced frames after weaving each field pair. An independent fixture uses chroma ramps to verify both directions of the quarter-row shift, vertical cropping, and plane order. Other tests exercise field pairing across frame number and picture order count wraps, IDR resets, and eight malformed or unsupported inputs.

Generated x264 streams exercise spatial and temporal direct prediction in both entropy modes with one to three consecutive B pictures, cropping, and IDR transitions. Header traces verify the prediction mode, all three CABAC initialization settings, and mid-row slice starts. Tests corrupt the second B slice and check that the decoder removes named outputs and emits no incomplete pictures to stdout.

A separate handcrafted stream uses constant reference levels of 40 and 201. Both FFmpeg and the native decoder must produce the exact sequence of levels 40, 121, 40, 201, 121, 201, 201. This checks rounded averaging, reference selection, display order, and the reference used by a subsequent P picture.

The generated tests also exercise both entropy modes with row-aligned slices, mid-row starts, and one macroblock per slice. Separate tests check the three filter modes and reject inconsistent slice headers without writing an incomplete picture.

## Reproduce the comparison

Build from the repository root using the README instructions. The first comparison downloads about 80.2 MiB of media and reference files into `build/fate`. The [manifest](../tests/fate-h264.sha256) pins both inputs and expected results by SHA-256. Subsequent runs verify the cache and can run offline.

```sh
./build.sh
python3 tests/check.py
python3 tests/test_fate_h264.py
python3 tests/fate_h264.py
```

The last command writes `build/fate-h264.json` and exits successfully only when all 151 streams pass. The legacy `--regression` flag runs the same strict comparison.

### Extended comparison

Run `python3 tests/fate_h264.py --extended` to include [nine additional pinned streams](../tests/fate-h264-extra.sha256) and write `build/fate-h264-extended.json`. This run passed 151 of 160 streams and exited with status 1. The decoder rejected the following inputs. Partial matches earn no credit. No stream exited successfully with different pixels.

| Sample | Matching frames before rejection | Total frames |
| --- | ---: | ---: |
| `FRExt1_Panasonic.avc` | 3 | 8 |
| `FRExt2_Panasonic.avc` | 1 | 15 |
| `FRExt3_Panasonic.avc` | 3 | 11 |
| `FRExt4_Panasonic.avc` | 1 | 10 |
| `FRExt_MMCO4_Sony_B.264` | 0 | 60 |
| `HPCAMAPALQ_BRCM_B.264` | 1 | 300 |
| `HPCAMOLQ_BRCM_B.264` | 0 | 100 |
| `HPCAQ2LQ_BRCM_B.264` | 0 | 100 |
| `HPCVMOLQ_BRCM_B.264` | 0 | 100 |

## What counts as a pass

1. FFmpeg remuxes each complete Annex B stream into MP4 with stream copy. The native decoder reads that MP4 and writes raw YUV420p. A nonzero exit never earns a pass.
2. Local FFmpeg decodes the original elementary stream with frame passthrough. The harness checks each frame size and zero-seeded Adler-32 against FFmpeg n7.1's [upstream framecrc records](https://github.com/FFmpeg/FFmpeg/tree/n7.1/tests/ref/fate), using the [H.264 test definitions](https://github.com/FFmpeg/FFmpeg/blob/n7.1/tests/fate/h264.mak). Only the pixel payload is compared.
3. The native output must match the complete local reference byte for byte in the same order. The report includes a SHA-256 digest for each passing stream. The offline comparison tests inject a changed byte, wrong lengths, an incorrect local reference, and failed exits.

A rejected stream can emit earlier pictures to stdout. The harness checks whether those bytes form a prefix of the reference in display order and end on a frame boundary. The report counts matching frames for diagnostics only. Rejected streams earn no partial credit.

## Scope

This is a project-specific adapter for [FATE](https://ffmpeg.org/fate.html). It measures decoded pixel equality for these samples. It does not test timestamps, audio, seeking, metadata, CLI compatibility, or performance. The separate generated regression suite checks additional features, including packet timing and stream copy. No result here establishes full FFmpeg compatibility or formal [ITU-T H.264.1 conformance](https://www.itu.int/rec/T-REC-H.264.1/en).
