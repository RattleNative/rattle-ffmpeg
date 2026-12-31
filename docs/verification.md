# Verifying H.264 output

The [recorded run](fate-h264.json) tests decoder source at commit `92f60d4` with a fixed subset of 28 [FFmpeg FATE H.264 samples](https://fate-suite.ffmpeg.org/h264-conformance/). The sample list includes Baseline, Main, Extended, and interlaced inputs. It is a development corpus selected by filename, not a random sample of videos or the full FATE suite.

| Result | Streams | Frames credited |
| --- | ---: | ---: |
| Complete byte match and upstream checksum match | 17 | 1,834 |
| Rejected before successful completion | 11 | 0 |
| Successful exit with different output | 0 | 0 |

The [previous report](https://github.com/RattleNative/rattle-ffmpeg/blob/a17fa3f/docs/fate-h264.json) credited 14 streams and 1,481 frames. The same 28 inputs and upstream checksum files were used in both runs. All 14 previously passing streams retained their decoded SHA-256 digests.

| Newly passing input | Decoder coverage | Frames |
| --- | --- | ---: |
| BASQP1_Sony_C | Multiple I slices with independent quantizers | 4 |
| BA1_FT_C | Raster-ordered slices starting mid-row | 299 |
| CVFC1_Sony_C | Multiple I and P slices with cropping | 50 |

The generated tests also exercise both entropy modes with row-aligned slices, mid-row starts, and one macroblock per slice. Separate tests check the three filter modes and reject inconsistent slice headers without writing an incomplete picture.

## Reproduce the comparison

Build from the repository root using the README instructions. The first comparison downloads about 14 MiB of media plus reference files into `build/fate`. The [manifest](../tests/fate-h264.sha256) pins both inputs and expected results by SHA-256. Subsequent runs verify the cache and can run offline.

```sh
./build.sh
python3 tests/check.py
python3 tests/test_fate_h264.py
python3 tests/fate_h264.py
```

The last command writes `build/fate-h264.json` and **returns 1** until all streams pass. Use `python3 tests/fate_h264.py --regression` to allow the [11 recorded rejections](../tests/fate-rejections.txt). This mode still fails on a newly rejected sample, wrong bytes, a reference discrepancy, or a decoder crash. Remove a sample from the rejection list when support lands.

## What counts as a pass

1. FFmpeg remuxes each complete Annex B stream into MP4 with stream copy. The native decoder reads that MP4 and writes raw YUV420p. A nonzero exit never earns a pass.
2. Local FFmpeg decodes the original elementary stream with frame passthrough. The harness checks each frame size and zero-seeded Adler-32 against FFmpeg n7.1's [upstream framecrc records](https://github.com/FFmpeg/FFmpeg/tree/n7.1/tests/ref/fate), using the [H.264 test definitions](https://github.com/FFmpeg/FFmpeg/blob/n7.1/tests/fate/h264.mak). Only the pixel payload is compared.
3. The native output must match the complete local reference byte for byte in the same order. The report includes a SHA-256 digest for each passing stream. The offline comparison tests inject a changed byte, wrong lengths, an incorrect local reference, and failed exits.

A rejected stream can emit earlier pictures to stdout. The report counts matching frames at the same positions for diagnostics only. Three B-picture samples emitted reference pictures in decode order before rejection. The report records their zero-based display indices separately. None earns partial credit.

## Scope

This is a project-specific adapter for [FATE](https://ffmpeg.org/fate.html). It measures decoded pixel equality for these samples. It does not test timestamps, audio, seeking, metadata, CLI compatibility, or performance. The separate generated regression suite checks additional features, including packet timing and stream copy. No result here establishes full FFmpeg compatibility or formal [ITU-T H.264.1 conformance](https://www.itu.int/rec/T-REC-H.264.1/en).
