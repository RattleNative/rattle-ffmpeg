# /// script
# dependencies = ["playwright==1.58.0", "RangeHTTPServer==1.4.0"]
# ///
"""Local upload-complete to first displayed frame. See docs/preview-bench.md."""

import csv
import os
import resource
import shutil
import subprocess as sp
import sys
import tempfile
import threading
import time
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright
from RangeHTTPServer import RangeRequestHandler

BUILD = Path(__file__).resolve().parents[1] / "build"
FF = ["ffmpeg", "-v", "error"]
VIDEO = [
    "-map",
    "0:v:0",
    "-vf",
    "scale=1280:720",
    "-pix_fmt",
    "yuv420p",
    "-c:v",
    "libx264",
    "-preset",
    "ultrafast",
    "-b:v",
    "3500k",
    "-maxrate",
    "3500k",
    "-bufsize",
    "8750k",
    "-profile:v",
    "high",
    "-g",
    "60",
    "-video_track_timescale",
    "90000",
    "-bf",
    "0",
]
AUDIO = [
    "-map",
    "0:a:0",
    "-c:a",
    "aac",
    "-b:a",
    "128k",
    "-ar",
    "48000",
    "-ac",
    "2",
    "-profile:a",
    "aac_low",
]
HLS = [
    "-f",
    "hls",
    "-hls_time",
    "2",
    "-hls_playlist_type",
    "event",
    "-hls_segment_type",
    "fmp4",
    "-hls_flags",
    "temp_file",
    "-hls_segment_filename",
    "s%d.m4s",
    "index.m3u8",
]
PLAY = """async url => {
    const v = document.querySelector('video');
    const frame = new Promise((resolve, reject) => {
        v.requestVideoFrameCallback(() => resolve(v.currentTime));
        v.onerror = () => reject(v.error.message);
        setTimeout(() => reject('frame timeout'), 15000);
        if (url.endsWith('.m3u8')) {
            const h = new Hls({startPosition: 0});
            h.on(Hls.Events.ERROR, (_, e) => {if (e.fatal) reject(e.details)});
            h.attachMedia(v);
            h.loadSource(url);
        } else v.src = url;
    });
    v.play().catch(() => {});
    return await frame;
}"""


class Handler(RangeRequestHandler):
    def handle(self):
        try:
            super().handle()
        except (ConnectionResetError, BrokenPipeError):
            pass  # Chromium cancels range requests during seeks and tab close.

    def log_message(self, *args):
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


def cpu():
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return usage.ru_utime + usage.ru_stime


def batch(src):
    for name, flags in [("720p", VIDEO), ("a_128k", AUDIO)]:
        sp.run([*FF, "-i", src, *flags, name + ".mp4"], check=True)
    specs = [
        f"in={name}.mp4,stream={kind},init_segment={name}_init.mp4,"
        f"segment_template={name}_$Number$.m4s,playlist_name={name}.m3u8"
        for name, kind in [("720p", "video"), ("a_128k", "audio")]
    ]
    sp.run(
        [
            BUILD / "packager",
            *specs,
            "--segment_duration",
            "5",
            "--fragment_duration",
            "2",
            "--hls_master_playlist_output",
            "index.m3u8",
        ],
        check=True,
        stdout=sp.DEVNULL,
    )
    Path("720p.mp4").unlink()
    Path("a_128k.mp4").unlink()


def trial(browser, base, src, mode, folder):
    native = mode == "rattle-event"
    if not native:
        folder.mkdir()
    page = browser.new_page()
    page.goto(base + "/player.html")
    os.chdir(folder.parent if native else folder)
    start_cpu = cpu()
    start = time.perf_counter()
    url = f"/{folder.name}/index.m3u8"
    process = None
    if mode == "direct":
        url = "/source.mp4"
    elif mode == "batch":
        batch(src)
    elif mode in ("ff-copy", "rattle-copy"):
        url = f"/{folder.name}/fast.mp4"
        args = (
            [*FF, "-i", src, "-c", "copy", "-movflags", "+faststart"]
            if mode == "ff-copy"
            else [BUILD / "rffmpeg", "-i", src, "-c", "copy"]
        )
        sp.run([*args, "fast.mp4"], check=True)
    else:
        flags = ["-c", "copy"] if mode == "event-copy" else [*VIDEO, *AUDIO]
        if native:
            process = sp.Popen(
                [
                    BUILD / "rffmpeg",
                    "-i",
                    src,
                    "-c",
                    "copy",
                    "-f",
                    "hls",
                    "-hls_time",
                    "2",
                    "-hls_segment_type",
                    "fmp4",
                    folder / "index.m3u8",
                ]
            )
        else:
            process = sp.Popen([*FF, "-i", src, *flags, *HLS])
        while not (
            (folder / "index.m3u8").exists() and (folder / "s0.m4s").stat().st_size
        ):
            if process.poll() is not None and not (folder / "index.m3u8").exists():
                raise RuntimeError("missing EVENT playlist")
            time.sleep(0.0002 if "--hls" in sys.argv else 0.002)
    ready = time.perf_counter() - start
    try:
        position = page.evaluate(PLAY, url)
        first = time.perf_counter() - start
    finally:
        if process and process.wait() != 0:
            raise RuntimeError("EVENT encode failed")
    if position > 0.5:
        raise RuntimeError(f"playback skipped the beginning: {position}")
    if process and "#EXT-X-ENDLIST" not in (folder / "index.m3u8").read_text():
        raise RuntimeError("unfinished playlist")
    page.close()
    size = sum(p.stat().st_size for p in folder.iterdir())
    os.chdir(src.parent)
    shutil.rmtree(folder)
    return ready, first, position, cpu() - start_cpu, size


def main():
    modes = ["batch", "event-720", "event-copy", "ff-copy", "rattle-copy", "direct"]
    if "--hls" in sys.argv:
        modes = ["event-copy", "rattle-event"]
    with tempfile.TemporaryDirectory() as work, sync_playwright() as pw:
        root = Path(work)
        shutil.copy(sys.argv[1], root / "hls.js")
        os.chdir(root)
        src = root / "source.mp4"
        sp.run(
            [
                *FF,
                "-f",
                "lavfi",
                "-i",
                "testsrc2=size=1920x1080:rate=30",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=440:sample_rate=48000",
                "-t",
                "30",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "21",
                "-g",
                "60",
                "-sc_threshold",
                "0",
                "-c:a",
                "aac",
                "-ac",
                "2",
                "-b:a",
                "128k",
                src,
            ],
            check=True,
        )
        if "--long" in sys.argv:
            src.rename("clip.mp4")
            sp.run(
                [*FF, "-stream_loop", "9", "-i", "clip.mp4", "-c", "copy", src],
                check=True,
            )
        Path("player.html").write_text(
            '<script src="/hls.js"></script><video muted></video>'
        )
        server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=work))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        writer = csv.writer(sys.stdout, lineterminator="\n")
        writer.writerow(
            ["run", "mode", "ready_s", "first_s", "position_s", "cpu_s", "extra_bytes"]
        )
        for i in range(
            10 if "--hls" in sys.argv else (3 if "--long" in sys.argv else 5)
        ):
            offset = i % len(modes)
            for mode in modes[offset:] + modes[:offset]:
                values = trial(
                    browser,
                    f"http://127.0.0.1:{server.server_port}",
                    src,
                    mode,
                    root / f"{mode}-{i}",
                )
                writer.writerow([i, mode, *(round(x, 5) for x in values)])
                sys.stdout.flush()
        browser.close()
        server.shutdown()


if __name__ == "__main__":
    main()
