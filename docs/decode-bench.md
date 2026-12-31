# High profile H.264 decode benchmark

## SIMD and B picture batching

On the same machine, a fresh comparison against 93bdd42 showed 31% higher throughput for 1080p I/P and 34% higher throughput for 720p I/P/B. CPU time fell by 23% and 25% respectively. Absolute timings vary between runs, so both revisions were measured together. The two output hashes below matched for all four programs.

| Test clip | Decoder | Wall ms | CPU ms | fps |
|---|---|---:|---:|---:|
| 1080p I/P | Rattle 93bdd42 | 1161.65 | 1145.53 | 103.30 |
| 1080p I/P | Rattle 77b19ef | 888.97 | 878.79 | 134.99 |
| 1080p I/P | FFmpeg 1 thread | 418.83 | 457.05 | 286.52 |
| 1080p I/P | FFmpeg automatic | 133.44 | 523.80 | 899.29 |
| 720p I/P/B | Rattle 93bdd42 | 424.68 | 420.59 | 141.28 |
| 720p I/P/B | Rattle 77b19ef | 317.87 | 314.96 | 188.76 |
| 720p I/P/B | FFmpeg 1 thread | 121.91 | 128.82 | 492.15 |
| 720p I/P/B | FFmpeg automatic | 67.51 | 170.51 | 888.69 |

The decoder now filters eight adjacent pixels at once for interior motion interpolation and normal horizontal deblocking. B prediction batches adjacent blocks when both reference lists agree on the vectors and reference tags across those blocks. The 720p input keeps implicit weighting disabled for comparison with 93bdd42. Separate tests cover weighted B pictures.

## Earlier scalar optimizations

On a Ryzen AI MAX+ 395 running Linux x86-64, the two optimizations in 236b4db and 4782569 raised 1080p throughput from 72.90 to 110.25 fps. Skipping inactive deblocking edges avoids per-pixel strength checks. The scalar motion interpolator pairs symmetric taps when all six samples are within the coded picture. FFmpeg n9.1 with one decoder thread was still 2.69 times as fast on this clip.

| Test clip | Decoder | Wall ms | CPU ms | fps |
|---|---|---:|---:|---:|
| 1080p I/P | Rattle a6412f2 | 1646.09 | 1627.48 | 72.90 |
| 1080p I/P | Rattle 4782569 | 1088.40 | 1077.51 | 110.25 |
| 1080p I/P | FFmpeg 1 thread | 404.76 | 441.10 | 296.47 |
| 1080p I/P | FFmpeg automatic | 137.87 | 509.80 | 870.41 |
| 720p I/P/B | Rattle a6412f2 | 531.26 | 523.43 | 112.94 |
| 720p I/P/B | Rattle 4782569 | 436.77 | 427.24 | 137.37 |
| 720p I/P/B | FFmpeg 1 thread | 126.67 | 134.76 | 473.66 |
| 720p I/P/B | FFmpeg automatic | 65.01 | 161.98 | 922.86 |

[Benchmark script](../tests/decode_bench.py) and [decoder verification](verification.md)

The script first compares SHA-256 hashes for the full decoded YUV420p output. It then rotates the execution order and reports medians of four warm runs to /dev/null. Timing includes CLI startup, MP4 demuxing, decoding and raw output. Rattle uses one thread. FFmpeg's input thread option controls the decoder. Both FFmpeg commands use one raw output thread. CPU time includes all child threads. These short synthetic clips do not measure real lecture throughput, HLS delivery or re-encoding costs.

## Reproduce

Build 93bdd42 for the SIMD comparison or a6412f2 for the earlier comparison in a separate checkout and save its binary as `build/initial8`. Omit `--prior` to compare the current build with FFmpeg alone. Use the [build instructions](../README.md#build-and-run) for both. The recorded build used Rattle e63b872a8.

```sh
ffmpeg -v error -f lavfi -i testsrc2=s=1920x1080:r=30:d=4 \
  -c:v libx264 -profile:v high -crf 22 \
  -x264-params threads=4:bframes=0:ref=3:keyint=60:scenecut=0:8x8dct=1 build/hi1080.mp4
ffmpeg -v error -f lavfi -i testsrc2=s=1280x720:r=30:d=2 \
  -c:v libx264 -profile:v high -crf 23 \
  -x264-params threads=2:bframes=2:b-pyramid=none:ref=3:weightb=0:weightp=0:scenecut=0:8x8dct=1 build/hi720.mp4
python3 tests/decode_bench.py build/hi1080.mp4 --prior build/initial8 --rounds 4
python3 tests/decode_bench.py build/hi720.mp4 --prior build/initial8 --rounds 4
```

The 120-frame 1080p output hashed to `932609427d322a86a062af67d08316be96efa44820d0e8a5a51711eb33509a0d`. The 60-frame 720p output hashed to `23bfaab16d3438cecf5e336d734fcf685676031eb38bdae7219be5ea47f7c911`. Input generation can vary across x264 builds.
