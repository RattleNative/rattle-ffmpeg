# rattle-ffmpeg

Two native Rattle tools for local MP4 and M4A files. `rffprobe` reports metadata and packet indexes as JSON. `rffmpeg` repacks MP4 files and extracts H.264 video or AAC-LC audio. Both run without FFmpeg libraries or subprocesses. Stream copy preserves compressed samples without decoding or re-encoding them.

## Build and run

On Linux x86-64, the build looks for the [Rattle compiler and standard library](https://github.com/RattleNative/rattle) under `../rattle/rattle`. Set `RATTLE_ROOT` to the directory containing `library/` and `build/rattle` to use another checkout. Set `RATTLE` to override the compiler path. The test checkout was at `e63b872a87f055343b360f2e84e20b7d76402f64`.

```sh
./build.sh
./build/rffprobe video.mp4
./build/rffprobe -show_packets video.mp4
./build/rffmpeg -i video.mp4 -c copy -f mp4 - > faststart.mp4
./build/rffmpeg -i video.mp4 -an -c:v copy -f h264 - > video.h264
./build/rffmpeg -i video.mp4 -vn -c:a copy -f adts - > audio.aac
```

Use the argument order shown above. Write to a new file. Shell redirection truncates an existing file before the tool opens its input. A read or write failure can leave partial output. Exit status 0 means success, 1 indicates a processing error, and 2 indicates invalid usage.

This experimental build uses `-O3 --unproved` and has no AnTT proofs. Use trusted local fixtures. The tools validate the structures they need and cannot guarantee that a complete file is decodable.

## Metadata and packet indexes

The metadata reader skips media payloads by box size. It supports 64-bit extended sizes and top-level boxes that extend to EOF. It reads movie duration from mvhd v0/v1, track type from hdlr, time base from mdhd, and FourCC and video dimensions from stsd. Rotation, cropping, and edits can affect the values a player displays.

Inputs must be nonfragmented, with known positive durations, up to 256 audio or video tracks, one sample description per track, and at most 4,096 mdat boxes. FourCC values must use printable ASCII excluding double quotes and backslashes.

`-show_packets` expands stsz, stsc, stco or co64, stts, ctts v0/v1, and stss. Each entry in the JSON `packets` array contains `stream_index`, byte offset `pos`, byte count `size`, decode timestamp `dts`, presentation timestamp `pts`, and a Boolean `key_frame`. Multiply timestamps by the stream's `time_base` to get seconds. AAC priming and B-frame reordering can produce negative timestamps.

- Entries follow file order. Each represents one MP4 sample. Other demuxers may group samples.
- Without stss, every sample is a sync sample. Without ctts, PTS equals DTS.
- The reader supports an optional unit-rate media edit with an optional leading empty edit. It adjusts the origin without trimming to the edit length. Delayed tracks can cause ffprobe to report a different duration from mvhd.
- The index accepts up to two million nonempty samples. Each must lie within an mdat box and cannot overlap another sample. Metadata queries skip index expansion.

## Fast-start MP4 remuxing

The MP4 writer places ftyp and moov before a single mdat so players can read the index first. It preserves tracks, timing tables, edits, and moov metadata. It packs referenced samples in file order, rewrites stco or co64, and drops free, skip, wide, and unreferenced media bytes.

Use unencrypted files with complete indexes. The writer reuses the original moov structure. It limits ftyp payloads to 64 KiB and moov payloads to 64 MiB. It rejects unsupported top-level boxes and offsets that would require upgrading stco to co64.

## H.264 Annex B extraction

Use one avc1 video track. The converter reads SPS, PPS, and the NAL length width from avcC. It replaces 1-, 2-, or 4-byte length prefixes with Annex B start codes and inserts parameter sets before the first IDR slice of each IDR picture. It rejects avc3, in-band SPS or PPS, samples over 64 MiB, and avcC payloads over 1 MiB.

## AAC-LC extraction

Use one audio track with a version 0 mp4a entry, a directly nested esds, a standard sample rate index, and channel configuration 1 through 7. Packets must appear in decode order and fit within 8,184 bytes each. The writer adds a 7-byte ADTS header to each AAC packet. Both elementary stream formats omit MP4 timestamps and edit lists.

## Tests and benchmarks

Install Python 3, ffprobe, and an FFmpeg build with libx264, AAC, and lavfi. The temporary directory must support sparse files.

```sh
python3 tests/check.py
python3 tests/check.py --bench 30
```

Tests compare metadata and packet fields against ffprobe, sort packets by file position, and derive keyframe status from the K flag. Remux tests compare packet SHA-256 hashes, sizes, timestamps, durations, and flags. Extraction tests compare raw bytes with FFmpeg, including multiple GOPs, signed composition offsets, fast-start files, and four slices per picture.

Historical measurements on an AMD Ryzen AI Max+ 395 running Linux x86-64 and FFmpeg n9.1 used two warmups and alternating timed runs. The table reports median wall time including process startup with stdout redirected to /dev/null.

| Workload | Runs | Rattle | FFmpeg tools |
| --- | ---: | ---: | ---: |
| Print version | 50 | 0.202 ms | 30.265 ms |
| Probe a 3-second 640x360 H.264/AAC clip at 30 fps | 50 | 0.260 ms | 33.791 ms |
| Extract 10 minutes of silent mono AAC at 48 kHz | 30 | 1.025 ms | 78.610 ms |

The AAC fixture contained 28,126 packets and produced 311,256 bytes of ADTS. A separate comparison measured 4.085 ms for individual packet reads and 0.614 ms for buffered reads. Startup overhead, the broader scope of ffprobe, and highly compressible silence limit what these measurements tell us about sustained throughput on interleaved media.

## License

[MIT](LICENSE)
