# High profile H.264 decode benchmark

## Concurrent CABAC decoding

[The latest 20 rounds](parallel-review.csv) used decoder 4675844 and benchmark 897c016. The benchmark divides verified raw YUV420p bytes by the size of one decoded picture. This counts paired fields as one picture even when the MP4 stores them as separate samples. The 1080p fixture still produced 120 complete frames and the same SHA-256 digest.

All 20 Rattle runs exceeded 921 fps, with a median of 1008.57 fps and minimum of 956.18 fps. FFmpeg automatic reached 969.77 fps median and 948.66 fps minimum. Median CPU times were 984.25 ms and 474.71 ms respectively. Both this run and the previous post-merge run omitted `--prior`. The previous misses below show that an individual passing run does not guarantee the same minimum on every rerun.

After merging main, [20 more rounds at 3b33b2d](parallel-merged.csv) on the same 1080p clip yielded 1031.19 fps median and 904.18 fps minimum. Rounds 5 and 9 fell below the threshold at 904.18 and 915.02 fps. FFmpeg automatic reached 956.57 fps median and 933.53 fps minimum. Median CPU times were 976.03 ms for Rattle and 474.99 ms for FFmpeg automatic. Complete output hashes matched. This second run omitted the older Rattle binary from the rotation. The two runs cannot isolate the effect of the merge.

On the Ryzen AI MAX+ 395 Linux host, all 20 runs of 46a678b exceeded 921 fps on the 120-frame 1080p I/P clip. Rattle finished ahead of FFmpeg automatic in 18 of the 20 rounds. The 720p clip includes B pictures and uses the sequential path. Both clips matched the complete YUV hashes below before and after timing.

| Clip | Decoder | Median wall ms | Median CPU ms | Median fps | Slowest fps |
|---|---|---:|---:|---:|---:|
| [1080p I/P, 20 rounds](parallel-1080.csv) | Rattle 0dcda71 | 732.22 | 729.21 | 163.88 | 149.63 |
| 1080p I/P | Rattle 46a678b | 117.87 | 981.90 | 1018.03 | 934.33 |
| 1080p I/P | FFmpeg 1 thread | 356.11 | 386.84 | 336.97 | 308.92 |
| 1080p I/P | FFmpeg automatic | 126.64 | 488.97 | 947.57 | 843.04 |
| [720p I/P/B, 4 rounds](parallel-720.csv) | Rattle 0dcda71 | 249.11 | 246.99 | 240.86 | 237.38 |
| 720p I/P/B | Rattle 46a678b | 229.67 | 228.78 | 261.24 | 258.65 |
| 720p I/P/B | FFmpeg 1 thread | 112.93 | 117.39 | 531.30 | 513.66 |
| 720p I/P/B | FFmpeg automatic | 55.93 | 152.14 | 1072.85 | 1006.72 |

The 1080p median throughput increased 6.21× over the previous Rattle build. It used 2.01× the CPU time of FFmpeg automatic. In five separate runs of the same commands, median peak RSS from Linux wait4 was 327.4 MiB for Rattle and 180.7 MiB for FFmpeg automatic. The 921 fps check only covers this short cached fixture on this host. Throughput can vary with CPU load, motion, frame dependencies and output bandwidth.

Each worker decodes one frame and publishes immutable filtered rows to later frames. Two independent groups can overlap when an IDR provides a split and the deferred output fits a 192 MiB budget. This budget covers only the later group's saved pixels. It excludes reference windows, working memory, input and thread stacks.

Generate the clips below and save a build of 0dcda71 as `build/pre-overall`. To compare only against FFmpeg, omit `--prior build/pre-overall`. The threshold applies to every timed Rattle run before rounding. Individual results are written even when the threshold fails.

```sh
python3 tests/decode_bench.py build/hi1080.mp4 --prior build/pre-overall --rounds 20 --min-fps 921 --csv build/parallel-1080.csv
python3 tests/decode_bench.py build/hi720.mp4 --prior build/pre-overall --rounds 4 --csv build/parallel-720.csv
```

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

The script first compares SHA-256 hashes for the full decoded YUV420p output. It then rotates the execution order and reports medians of warm runs to /dev/null. Timing includes CLI startup, MP4 demuxing, decoding and raw output. The earlier Rattle builds through 0dcda71 used one thread. FFmpeg's input thread option controls the decoder. Both FFmpeg commands use one raw output thread. CPU time includes all child threads. These short synthetic clips do not measure real lecture throughput, HLS delivery or re-encoding costs.

## Generate fixtures and reproduce earlier comparisons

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
