# rattle-ffmpeg

Two native Rattle tools for local MP4, M4A, and raw video. `rffprobe` reports metadata and packet indexes as JSON. `rffmpeg` cuts and repacks MP4 files, writes fMP4 HLS previews, and extracts H.264 video or AAC-LC audio. It also converts and scales raw frames and includes an experimental H.264 decoder for subsets of Baseline, Main, Extended, and High profiles. Both run without FFmpeg libraries or subprocesses. Stream copy preserves compressed samples without decoding or re-encoding them.

## Build and run

On Linux x86-64, the build looks for the [Rattle compiler and standard library](https://github.com/RattleNative/rattle) under `../rattle/rattle`. Set `RATTLE_ROOT` to the directory containing `library/` and `build/rattle` to use another checkout. Set `RATTLE` to override the compiler path. The test checkout was at `e63b872a87f055343b360f2e84e20b7d76402f64`.

```sh
./build.sh
./build/rffmpeg --help
./build/rffprobe video.mp4
./build/rffprobe -show_packets video.mp4
./build/rffmpeg -i video.mp4 -c copy faststart.mp4
./build/rffmpeg -ss 0.95 -i video.mp4 -t 0.5 -c copy clip.mp4
./build/rffmpeg -i video.mp4 -an -c:v copy video.h264
./build/rffmpeg -i video.mp4 -vn -c:a copy audio.aac
```

Use the argument order shown above. The program infers the format from the lowercase extension for each operation. It creates a new file exclusively and refuses existing paths, including symbolic links. If processing fails, it tries to remove the new file. An interrupted process can leave partial output.

To stream to stdout, specify the format and use `-` as the destination. For example, `./build/rffmpeg -i video.mp4 -c copy -f mp4 -` writes a fast-start MP4 to stdout. Other supported formats are `-f adts` and `-f h264`. Shell redirection can truncate an existing file before the program starts.

Exit status 0 means success, 1 indicates a processing error, and 2 indicates invalid usage.

This experimental build uses `-O3 --unproved` and has no AnTT proofs. Use trusted local fixtures. The tools validate the structures they need and cannot guarantee that a complete file is decodable.

## Raw video

Use tightly packed 8-bit frames with no headers, padding, or timestamps. Use a file path or `-` for stdin or stdout. Each command processes every complete frame. Empty input and a partial final frame cause an error. Earlier frames may already have reached stdout.

```sh
# Interleave U and V without changing luma or chroma values.
./build/rffmpeg -f rawvideo -pix_fmt yuv420p -s 1920x1080 -i input.yuv \
  -pix_fmt nv12 -f rawvideo output.nv12

# Reduce both dimensions by half, producing 960x540 YUV420p.
./build/rffmpeg -f rawvideo -pix_fmt yuv420p -s 1920x1080 -i input.yuv \
  -vf scale=iw/2:ih/2:flags=area -pix_fmt yuv420p -f rawvideo half.yuv

# Scale 4K to 1080p and write NV12 in one pass.
./build/rffmpeg -filter_threads 4 -f rawvideo -pix_fmt yuv420p -s 3840x2160 -i input4k.yuv \
  -vf scale=iw/2:ih/2:flags=area -pix_fmt nv12 -f rawvideo half.nv12

# Convert packed RGB24 to limited-range planar BT.709.
./build/rffmpeg -f rawvideo -pix_fmt rgb24 -s 1920x1080 -i input.rgb \
  -vf scale=out_color_matrix=bt709:out_range=tv -pix_fmt yuv444p -f rawvideo output.yuv
```

Put `-filter_threads N` before `-f rawvideo` to use 1 to 32 threads, including the caller. The default is 1. The filter splits each frame into independent bands aligned to the chroma grid. Small frames use fewer threads when there are fewer row groups. Workers finish before the program writes the frame, so frame order stays intact. The half-size NV12 filter averages the chroma blocks and writes interleaved UV pairs directly, avoiding an intermediate planar frame.

These are the supported format and filter combinations. Each dimension must be between 1 and 16,384, with at most 67,108,864 pixels per frame. YUV420p input requires even dimensions. Half-size scaling requires both dimensions to be divisible by four. It averages each 2x2 block with one rounding step. When a chroma dimension shrinks to one sample, the converter selects the second input sample along that axis to match FFmpeg n9.1. The RGB path uses fixed-point coefficients and accepts odd dimensions.

## Metadata and packet indexes

The metadata reader skips media payloads by box size. It supports 64-bit extended sizes and top-level boxes that extend to EOF. It reads movie duration from mvhd v0/v1, track type from hdlr, time base from mdhd, and FourCC and video dimensions from stsd. Rotation, cropping, and edits can affect the values a player displays.

Inputs must be nonfragmented, with known positive durations, up to 256 audio or video tracks, one sample description per track, and at most 4,096 mdat boxes. FourCC values must use printable ASCII excluding double quotes and backslashes.

`-show_packets` expands stsz, stsc, stco or co64, stts, ctts v0/v1, and stss. Each entry in the JSON `packets` array contains `stream_index`, byte offset `pos`, byte count `size`, decode timestamp `dts`, presentation timestamp `pts`, and a Boolean `key_frame`. Multiply timestamps by the stream's `time_base` to get seconds. AAC priming and B-frame reordering can produce negative timestamps.

- Entries follow file order. Each represents one MP4 sample. Other demuxers may group samples.
- Without stss, every sample is a sync sample. Without ctts, PTS equals DTS.
- The reader supports an optional unit-rate media edit with an optional leading empty edit. It adjusts the origin without trimming to the edit length. Delayed tracks can cause ffprobe to report a different duration from mvhd.
- The index accepts up to two million nonempty samples. Each must lie within an mdat box and cannot overlap another sample. Metadata queries skip index expansion.

## Keyframe-aligned MP4 clips

Use `-ss` before the input to specify the start time and `-t` after the input to specify the duration. Both accept decimal seconds with up to six fractional digits. The duration must be positive.

The writer includes whole groups of pictures (GOPs). It starts at the last sync sample at or before the requested start and stops just before the first sync sample at or after the requested end, or at the video end. For example, with sync samples every 0.8 seconds, the command above requests 0.95 to 1.45 seconds and produces 0.8 to 1.6 seconds. The tool prints the selected interval to stderr. **The clip can include footage before and after the requested interval.**

Use a single avc1 video track with closed GOPs and optionally one mp4a audio track. The writer relies on the input sync table. It checks for reordered pictures crossing the cut and rejects unsupported ranges, including intervals with no overlapping samples on a required track. It rebuilds the timing, size, sync, and chunk tables, writes one sample per chunk using co64, and places moov before mdat. The clip omits unrelated movie metadata and sample groups.

Audio samples that overlap the selected interval remain intact. The edit list accounts for partial leading samples and delayed audio. A player that ignores edits may present extra audio at the edges. Packet data stays byte-identical, but the audio decoder may lack preceding samples at a cut. The clip writer limits each track's accumulated sample duration and the movie duration to fewer than 4,294,967,295 ticks in their respective time bases.

## Fast-start MP4 remuxing

The MP4 writer places ftyp and moov before a single mdat so players can read the index first. It preserves tracks, timing tables, edits, and moov metadata. It packs referenced samples in file order, rewrites stco or co64, and drops free, skip, wide, and unreferenced media bytes.

Use unencrypted files with complete indexes. The writer reuses the original moov structure. It limits ftyp payloads to 64 KiB and moov payloads to 64 MiB. It rejects unsupported top-level boxes and offsets that would require upgrading stco to co64.

## Native HLS preview

```sh
./build/rffmpeg -i video.mp4 -c copy -f hls -hls_time 2 -hls_segment_type fmp4 preview/index.m3u8
```

Use a **new directory** under an existing parent and the exact playlist name `index.m3u8`. The writer creates `init.mp4` and numbered `s0.m4s`, `s1.m4s`, … files. It atomically replaces the EVENT playlist after each complete fragment and adds ENDLIST on success. A failure can leave an incomplete directory. Use a separate destination for each job.

Use a trusted, complete, nonfragmented MP4 with one avc1 track starting at presentation time zero and optional AAC-LC ending within 100 ms of video. Each track must select a self-contained MP4 data reference. Use closed GOPs and accurate sync flags. Each segment starts on a sync sample at least the requested interval from the previous cut. The last segment may be shorter. The writer indexes the entire source before publishing, retains compressed samples including AAC priming, and shifts both clocks together to avoid negative decode times. It does not apply edit-list trimming. Limits are 16,384 segments and 256 MiB of media per fragment.


The [preview benchmark](docs/preview-bench.md) compares FFmpeg and Rattle stream copy through Chromium and hls.js.

## Experimental H.264 decoding

The native decoder handles subsets of H.264 Baseline, Main, Extended, and High profiles in MP4. Most camera recordings and web videos use unsupported coding tools. To try a known input, generate three moving test frames as IDR pictures with x264, decode them with Rattle, and compare the raw bytes with FFmpeg.

```sh
ffmpeg -v error -f lavfi -i testsrc2=s=1920x1080:r=3:d=1 \
  -c:v libx264 -profile:v baseline -qp 24 \
  -x264-params keyint=1:threads=1 fixture.mp4
./build/rffmpeg -i fixture.mp4 -an -pix_fmt yuv420p -f rawvideo decoded.yuv
ffmpeg -v error -i fixture.mp4 -an -pix_fmt yuv420p -f rawvideo - | cmp decoded.yuv -
```

The middle command runs entirely in Rattle. Use `-` instead of `decoded.yuv` to pipe frames to another tool. Each frame contains the visible Y, U, and V planes after SPS cropping. Output has no audio, header, or timestamps. The decoder reads samples in decode order and emits supported pictures in display order without applying edit-list trimming.

- Use one avc1 track, one SPS and one or more picture parameter sets (PPS), 8-bit 4:2:0, and one picture per sample starting with an IDR picture. Progressive I and P pictures support picture order count types 0, 1, and 2. Coded width and height are limited to 8,192 each.
- A CAVLC IDR slice can mix I_PCM, Intra16x16, and Intra4x4 macroblocks. The decoder supports vertical, horizontal, DC, and plane prediction for Intra16x16 and chroma, plus all nine Intra4x4 luma modes.
- The decoder reads coded block patterns and uses neighboring coefficient counts to decode CAVLC residuals. It reconstructs luma and chroma DC and AC coefficients using inverse scaling and integer transforms. The CAVLC tables follow [ITU-T H.264](https://www.itu.int/rec/T-REC-H.264/en) (August 2021), Tables 9-5 and 9-7 through 9-10.
- The in-loop deblocking filter runs on the reconstructed Y, U, and V planes before cropping. It honors the slice alpha and beta offsets. Mode 1 disables filtering. Mode 2 filters edges within each slice and skips edges between slices. If the PPS omits filter controls, the decoder uses mode 0 with zero offsets.
- Progressive CAVLC and CABAC I, P, and B pictures may contain multiple slices of the same type in raster order. Progressive CABAC also supports mixed I/P anchors and mixed pictures containing B slices. Each slice can start mid-row. The decoder resets prediction and entropy state at each boundary, then filters the complete picture. Only reference pictures enter the reference buffer.
- Arbitrary slice ordering and flexible macroblock ordering remain unsupported. An error after a valid picture can leave earlier frames on stdout. Named outputs follow the cleanup behavior above.

### Parallel decoding

The decoder automatically pipelines eligible progressive CABAC streams with one slice per frame, IDR and reference P pictures, and a fixed parameter set. Workers wait for the required rows of earlier frames to finish deblocking. Output stays in picture order. Up to 16 frames can run concurrently, including two groups of up to eight when a suitable IDR boundary is available.

Set `RFFMPEG_TRACE_DECODE=1` to print the selected AVC decoder path on stderr.

The fast path preflights up to 2,048 video samples and 32 MiB of compressed video. It requires a coded height of at least 128 and at most 4,096 × 2,160 coded pixels in total. Larger inputs and other supported layouts use the sequential decoder. The [throughput and memory comparison](docs/decode-bench.md#concurrent-cabac-decoding) includes the slowest of 20 runs and the CPU cost.

### High profile subset

The decoder supports progressive and interlaced 8-bit 4:2:0 High profile I, P and non-reference B pictures with 4x4 and 8x8 luma transforms. Both CAVLC and CABAC support all nine Intra8x8 prediction modes. The frame and field scans and CABAC contexts follow [ITU-T H.264](https://www.itu.int/rec/T-REC-H.264/en), Tables 8-14, 9-16, 9-24, and 9-43.

The decoder accepts flat, default, and custom 4x4 and 8x8 scaling lists in the sequence and picture parameter sets. Use equal Cb and Cr quantizer offsets and disable transform bypass. Progressive B pictures support explicit and implicit weights with the reference ordering described below. Disable hierarchical B pictures with `b-pyramid=none`. See the [decode benchmark](docs/decode-bench.md) for reproducible x264 inputs and single-thread and automatic FFmpeg comparisons.

### Main profile CABAC

Use this command to exercise CABAC with three independently coded Main profile pictures.

```sh
ffmpeg -v error -f lavfi -i testsrc2=s=1920x1080:r=3:d=1 \
  -pix_fmt yuv420p -c:v libx264 -profile:v main -qp 24 \
  -x264-params threads=1:keyint=1:cabac=1 main.mp4
./build/rffmpeg -i main.mp4 -an -pix_fmt yuv420p -f rawvideo main.yuv
ffmpeg -v error -i main.mp4 -an -pix_fmt yuv420p -f rawvideo - | cmp main.yuv -
```

The CABAC decoder handles Intra4x4 and Intra16x16 prediction in I and P pictures, including chroma residuals, cropping, and deblocking. Its probability tables follow ITU-T H.264 (August 2021), Tables 9-12 through 9-23, 9-44, and 9-45. P slices support all three CABAC initialization modes, including mixed skipped and coded macroblocks. CABAC I_PCM blocks preserve the raw planes and restart arithmetic decoding with the existing probability states.

### P pictures and reference management

Generate one IDR picture followed by seven P pictures with up to three short-term references. Compare the decoded bytes with FFmpeg.

```sh
ffmpeg -v error -f lavfi -i testsrc2=s=1920x1080:r=8:d=1 \
  -c:v libx264 -profile:v baseline -qp 18 \
  -x264-params threads=1:scenecut=0:ref=3 motion.mp4
./build/rffmpeg -i motion.mp4 -an -pix_fmt yuv420p -f rawvideo motion.yuv
ffmpeg -v error -i motion.mp4 -an -pix_fmt yuv420p -f rawvideo - | cmp motion.yuv -
```

The first slice selects a PPS by ID. All slices of the picture must use the same ID. A sample can add or replace a PPS before its first slice if the PPS refers to the configured SPS. Multiple PPS IDs use the sequential decoder.

The decoded picture buffer retains up to 16 references. Each IDR resets the window. Reference pictures normally use consecutive frame numbers and sliding-window eviction. Progressive Baseline streams also support the following features.

- Adaptive marking can remove short-term and long-term references, promote a picture to a long-term index, set the long-term limit, reset the buffer, or assign the current picture a long-term index. All slices must agree on the commands.
- Signaled frame number gaps occupy reference list positions. Prediction from a missing picture fails.
- Streams with explicit bottom field order counts can reorder up to 16 pending pictures. Use equal top and bottom presentation times and picture order count type 0. Reference-only streams also support type 1 with explicit deltas.
- Single-slice CAVLC non-reference P pictures use picture order count type 0 and share the next reference frame number. With explicit bottom field counts, they can precede the latest reference in display order. Otherwise they must arrive in increasing display order.

Progressive CAVLC reference P pictures also support constrained intra prediction.

- The decoder uses the active reference count from the PPS or slice header. It supports short-term list reordering and selects a reference per partition. Subpartitions within an 8x8 region share its reference.
- P slices support explicit weights and offsets for Y, Cb, and Cr. The decoder applies these per reference after motion interpolation and before adding residuals.
- With ordinary sliding-window marking, a single-slice all-skip P picture with identity weights shares the filtered pixels of the first picture in the current reference list. Other weights produce a separate picture. Both cases occupy a distinct position in the window.
- P slices can mix P-skip, inter prediction, Intra4x4, and Intra16x16. Supported inter partitions include 16x16, 16x8, 8x16, and 8x8. Each 8x8 region can also split into 8x4, 4x8, or 4x4 subpartitions. CAVLC P slices still exclude PCM blocks.
- The decoder filters P pictures before using them as references. It derives each edge strength from intra prediction, nonzero luma coefficients, reference picture changes, and motion vector differences. Tests compare filtered and unfiltered output at the one-pixel motion threshold on all three planes.
- Motion compensation uses quarter-sample luma and eighth-sample chroma interpolation on the coded picture before cropping. Tests exercise all 64 chroma phases, frame number wraparound, reference resets, mixed skip runs, and malformed P slices.

### Non-reference B pictures

For progressive streams, the decoder supports spatial and temporal direct prediction with CAVLC in Main, Extended and High profiles and with CABAC in Main and High profiles. Use picture order count type 0, at least two short-term reference slots, default reference list ordering for B slices, and unweighted, implicit, or explicit weighted biprediction. High profile also supports a single reference slot for unweighted non-reference B pictures. Both lists then use the same retained frame. Explicit weights apply separately to luma, Cb, and Cr. A single-slice CAVLC P picture can precede the IDR in display order when it uses the IDR as its only reference. Mixed CABAC pictures containing B slices can become short-term references when they arrive in display order between pending anchors. The hierarchical mode below also accepts pictures made entirely of reference B slices.

With default B lists and no explicit bottom field counts, the decoder can hold up to two future reference pictures for display. B pictures must arrive in increasing display order. Each partition can use one reference list or the rounded average of both predictions. Temporal direct prediction scales the colocated motion vector using the distances between pictures. The decoder drains pending pictures at IDR boundaries and at the end of the stream.

This example compares a multi-slice CABAC stream with temporal direct prediction against FFmpeg.

```sh
ffmpeg -v error -f lavfi -i testsrc2=s=320x180:r=48:d=1 \
  -c:v libx264 -profile:v main -crf 23 \
  -x264-params threads=1:ref=3:bframes=2:b-pyramid=none:b-adapt=0:direct=temporal:weightb=1:weightp=0:scenecut=0:cabac=1:keyint=16:slice-max-mbs=17 temporal.mp4
./build/rffmpeg -i temporal.mp4 -an -pix_fmt yuv420p -f rawvideo temporal.yuv
ffmpeg -v error -i temporal.mp4 -an -fps_mode passthrough -pix_fmt yuv420p -f rawvideo - | cmp temporal.yuv -
```

### Hierarchical B pictures

Progressive Main profile CAVLC streams can use B pictures as short-term references. Use one slice per picture, picture order count type 0, explicit zero bottom field deltas, and at least two reference slots. B pictures require spatial direct prediction, unweighted prediction, and one active entry in each list. Either list can select a different short-term picture. Reference B pictures use sliding-window marking. I and P pictures can also remove short-term references explicitly.

This mode queues up to 16 pictures for display independently of reference eviction. It retains motion information for spatial direct prediction when a later B picture references a previous B picture.

### Complementary fields and PAFF

Picture-adaptive frame/field coding (PAFF) lets a stream switch between full frames and complementary fields. Use Main profile, picture order count type 0, default reference lists, and one to eight short-term reference frames. Each MP4 sample carries a frame or a single field. Fields must arrive top first, share a frame number, and advance in display order.

Both CAVLC and CABAC support I and P references, single-slice leading non-reference P pictures, and spatial or temporal direct B pictures. Spatial direct B frames require 8x8 direct inference. The bottom field of a frame can share the top field’s picture order count or follow it by one. Frame prediction interleaves the rows of each reference pair before sampling.

High profile also supports unweighted B fields with one retained reference pair and picture order count type 0. Both reference fields must have the same order count. Each list has one active field, and the two lists select opposite parities.

Extended profile PAFF supports CAVLC I and P references with picture order count type 1 and a single positive offset per cycle. Frames and top-first field pairs can share a reference buffer. List changes can select short-term and long-term references. Field commands that remove a short-term reference or promote it to a long-term index must cover both fields in the pair. Non-reference B fields support temporal direct prediction with one future field pair, default B reference lists, and unweighted prediction. Spatial direct prediction and full-frame B pictures remain unsupported in this mode.

For separate fields in Main and High profiles, both CAVLC and CABAC support I and P reference fields and unweighted B fields with multiple slices. Temporal direct prediction can use either of two pending reference pairs. Spatial direct prediction can use a future frame or a pair of fields. High profile complementary fields may share a picture order count. Separate fields also support picture order count type 1 with a single positive reference offset per cycle.

The decoder adjusts chroma motion for opposite-parity references and filters each field separately. It interleaves the cropped top and bottom rows of each Y, U, and V plane without deinterlacing. It delays reference output so intervening pictures can appear in display order. A missing bottom field causes an error.

### MBAFF pictures

Macroblock-adaptive frame/field coding (MBAFF) lets each vertical pair of macroblocks use frame rows or alternating field rows. Use Main or High profile with CAVLC or CABAC. For picture order count type 0, use default reference lists. The decoder supports I and unweighted P pictures, including leading non-reference P pictures that precede the IDR in display order. With type 0, non-reference B pictures support spatial and temporal direct prediction. They require 8x8 direct inference, unweighted prediction, and one or two future reference frames.

The decoder reads alternate rows for field motion compensation, adjusts chroma for the reference field's parity, and filters mixed boundaries using both neighboring quantizers. It can hold two reference frames for display when the buffer has at least three slots. Weighted prediction and reference B pictures remain unsupported.

MBAFF frames support constrained intra prediction and multiple slices starting on macroblock pair row boundaries. Slices must arrive in order and share the same picture type, active reference counts, direct prediction mode, and deblocking settings. Each slice resets prediction and entropy state. Deblocking must either span slice boundaries or be disabled.

Picture order count type 1 requires a single positive reference offset per cycle. I and P references must be full frames. P slices may reorder short-term and long-term references. Adaptive marking supports operations 1 through 4. Non-reference B frames and fields require temporal direct prediction, default lists, one future anchor, and at least one past short-term anchor.

A type 0 MBAFF sequence can switch between full frames and complementary I, P, or non-reference B fields. Use one slice per field and up to eight reference frames. An IDR pair may start with either parity. Other pairs must start with the top field. Both reference fields share a frame number, and their picture order counts must be equal or advance by one. Separate B fields require temporal direct prediction. The decoder weaves each completed reference pair into a frame and splits earlier frames into fields when needed.

This example interlaces moving frames, encodes runs of two B pictures, and compares the complete output against FFmpeg.

```sh
ffmpeg -v error -f lavfi -i testsrc2=s=320x240:r=32:d=1 \
  -vf interlace=scan=tff:lowpass=off -c:v libx264 -profile:v main -crf 23 \
  -x264-params threads=1:ref=3:bframes=2:b-pyramid=none:b-adapt=0:direct=spatial:weightb=0:weightp=0:scenecut=0:cabac=0:tff=1 mbaff.mp4
./build/rffmpeg -i mbaff.mp4 -an -pix_fmt yuv420p -f rawvideo mbaff.yuv
ffmpeg -v error -i mbaff.mp4 -an -fps_mode passthrough -pix_fmt yuv420p -f rawvideo - | cmp mbaff.yuv -
```

### Decoder tests

The [H.264 FATE comparison report](docs/fate-h264.json) records **151 of 151 complete streams** in the pinned subset. All 16,182 frames match both FFmpeg n7.1 upstream frame checksums and local FFmpeg n9.1 output bytes. The extended comparison passes 151 of 160 streams and exits with status 1 for nine rejected inputs. See the [verification procedure and limitations](docs/verification.md) to reproduce the comparison.

The tests compare raw output byte for byte with FFmpeg for moving 1080p pictures, gradients, color bars, and deterministic noise at eight quantizer settings. Filter tests compare all 52 luma quantizers and use FFmpeg with filtering disabled to verify that the fixtures exercise the filter. Reference tests cover all 16 slots, list changes across frame number wraparound, and missing references. Handcrafted streams cover mixed PCM and predicted blocks, asymmetric cropping, escaped payload bytes, and failures in later samples.

## H.264 Annex B extraction

Use one avc1 video track. The converter reads SPS, PPS, and the NAL length width from avcC. It replaces 1-, 2-, or 4-byte length prefixes with Annex B start codes and inserts parameter sets before the first IDR slice of each IDR picture. It rejects avc3, in-band SPS or PPS, samples over 64 MiB, and avcC payloads over 1 MiB.

## AAC-LC extraction

Use one audio track with a version 0 mp4a entry, a directly nested esds, a standard sample rate index, and channel configuration 1 through 7. Packets must appear in decode order and fit within 8,184 bytes each. The writer adds a 7-byte ADTS header to each AAC packet. Both elementary stream formats omit MP4 timestamps and edit lists.

## Tests and benchmarks

Install Python 3, ffprobe, and an FFmpeg build with libx264, AAC, lavfi, and the `trace_headers` bitstream filter. The temporary directory must support sparse files.

```sh
python3 tests/check.py
python3 tests/check.py --bench 30
```

Tests compare metadata and packet fields against ffprobe, sort packets by file position, and derive keyframe status from the K flag. Clip tests compare source packet hashes, rebased timestamps, and decoded video frame checksums, then decode the complete clip with FFmpeg. Remux tests compare packet SHA-256 hashes, sizes, timestamps, durations, and flags. Extraction tests compare raw bytes with FFmpeg, including multiple GOPs, signed composition offsets, fast-start files, and four slices per picture.

Historical measurements on an AMD Ryzen AI Max+ 395 running Linux x86-64 and FFmpeg n9.1 used two warmups and alternating timed runs. The table reports median wall time including process startup with stdout redirected to /dev/null.

| Workload | Runs | Rattle | FFmpeg tools |
| --- | ---: | ---: | ---: |
| Print version | 50 | 0.202 ms | 30.265 ms |
| Probe a 3-second 640x360 H.264/AAC clip at 30 fps | 50 | 0.260 ms | 33.791 ms |
| Extract 10 minutes of silent mono AAC at 48 kHz | 30 | 1.025 ms | 78.610 ms |

The AAC fixture contained 28,126 packets and produced 311,256 bytes of ADTS. A separate comparison measured 4.085 ms for individual packet reads and 0.614 ms for buffered reads. Startup overhead, the broader scope of ffprobe, and highly compressible silence limit what these measurements tell us about sustained throughput on interleaved media.

### Raw video benchmark

```sh
python3 tests/raw_bench.py --width 1920 --height 1080 --frames 24 --rounds 15
```

The benchmark generates deterministic random input, checks all output bytes against FFmpeg, and rotates program order after two warmups. Pass `--scalar build/scalar` to include a saved build from commit `a5eadf3`. That version uses ordinary loops that the compiler can still vectorize.

The following medians include startup, warm input reads, and output to /dev/null. FFmpeg n9.1 used its default thread settings. These figures measure a complete 24-frame CLI job on the Linux host described above.

| Operation | rffmpeg | Earlier Rattle build | FFmpeg |
| --- | ---: | ---: | ---: |
| YUV420p to NV12 | 8.341 ms | 8.652 ms | 48.156 ms |
| YUV420p to half-size YUV420p | 9.165 ms | 9.399 ms | 45.946 ms |
| RGB24 to BT.709 YUV444p | 63.307 ms | 64.200 ms | 86.341 ms |

Only the half-size filter uses explicit SIMD in the current implementation. Small timing differences between Rattle builds may reflect run-to-run variability. Process startup contributes substantially to short jobs.

### 4K filter and thread comparison

```sh
python3 tests/raw_bench.py --width 3840 --height 2160 --frames 12 --rounds 10 --threads 1 2 4 8
python3 tests/fusion_bench.py --frames 12 --rounds 10
```

Each cell shows median milliseconds for all 12 frames. The benchmark checks file output byte for byte before timing, rotates execution order, reads warm files, and writes to /dev/null. Timings include CLI startup and worker creation. FFmpeg n9.1 uses its default thread configuration.

| Operation | 1 thread | 2 threads | 4 threads | 8 threads | FFmpeg |
| --- | ---: | ---: | ---: | ---: | ---: |
| 4K YUV420p to 4K NV12 | 20.254 | 19.898 | 19.257 | 18.714 | 86.353 |
| 4K YUV420p to 1080p YUV420p | 25.062 | 25.717 | 23.313 | 22.422 | 78.793 |
| 4K YUV420p to 1080p NV12 | 19.334 | 20.074 | 19.742 | 19.379 | 74.229 |
| 4K RGB24 to 4K BT.709 YUV444p | 130.088 | 116.104 | 108.137 | 102.409 | 150.271 |

On this host, eight threads reduced RGB conversion time by 21% relative to one. Additional threads gave little benefit for the combined scale and NV12 operation. Use `--modes half-nv12` to isolate that operation. The earlier scalar build lacks this mode, so the benchmark skips that reference for this case.

In a separate comparison, two single-threaded Rattle processes connected by a pipe took 27.367 ms. One single-threaded process combining the same filters took 19.761 ms and produced identical bytes. The difference includes the extra process launch and pipe transfers.

### Fast-start remux benchmark

Generate a larger interleaved fixture in a fresh build directory, or pass your own H.264/AAC MP4 to the benchmark.

```sh
ffmpeg -v error -f lavfi -i testsrc2=s=1920x1080:r=30:d=8 \
  -f lavfi -i sine=d=8 -threads 6 -c:v libx264 -preset ultrafast \
  -crf 14 -c:a aac build/seed.mp4
ffmpeg -v error -stream_loop 3 -i build/seed.mp4 -c copy build/big.mp4
python3 tests/remux_bench.py build/big.mp4 --rounds 20
```

The script checks that moov precedes mdat and compares each stream's codec, time base, packet hashes, PTS, and DTS with the input before timing. The reference uses FFmpeg with `-map 0 -c copy -movflags +faststart`. Use `--reference build/prior` to compare against a previous rffmpeg binary that supports named files.

On the same Linux host, the 91.67 MiB fixture contained 960 video and 1,381 audio packets. Each comparison used two warmups followed by 20 alternating runs per program. The medians include process startup and writing a new file to the filesystem cache. They exclude verification, deletion, and forced disk synchronization.

| Comparison | Current rffmpeg | Reference |
| --- | ---: | ---: |
| FFmpeg n9.1 | 14.682 ms | 74.017 ms |
| rffmpeg at 6f1a3e6 | 13.934 ms | 39.389 ms |

The current writer copies adjacent samples in 256 KiB blocks and seeks across gaps. These results cover warm-cache CLI latency on one synthetic input. They do not measure cold storage, durable writes, or transcoding.

## License

[MIT](LICENSE)
