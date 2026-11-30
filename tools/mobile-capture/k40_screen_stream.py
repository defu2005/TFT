"""Serve a short Android screen recording as authenticated HLS over loopback."""

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re
import secrets
import shutil
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
import time


def adb_status(adb):
    properties = {"device": "ro.product.device", "abi": "ro.product.cpu.abi", "android": "ro.build.version.release"}
    status = subprocess.check_output([*adb, "get-state"], text=True, timeout=3).strip()
    if status != "device":
        raise RuntimeError("ADB transport is unavailable")
    result = {"state": status}
    for name, prop in properties.items():
        result[name] = subprocess.check_output(
            [*adb, "shell", "getprop", prop], text=True, timeout=3,
        ).strip()
    return result


def handler_for(directory, key, adb_probe):
    class ScreenHandler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_GET(self):
            if not secrets.compare_digest(self.headers.get("Authorization", ""), f"Bearer {key}"):
                self.send_error(401)
                return
            if self.path == "/adb/device" and adb_probe is not None:
                try:
                    data = json.dumps(adb_probe()).encode("utf-8")
                except (RuntimeError, subprocess.SubprocessError, OSError):
                    self.send_error(503, "ADB device unavailable")
                    return
                self.send_data(data, "application/json")
                return
            if self.path == "/index.m3u8":
                content_type = "application/vnd.apple.mpegurl"
            elif re.fullmatch(r"/chunk-[0-9]+\.ts", self.path):
                content_type = "video/mp2t"
            else:
                self.send_error(404)
                return
            try:
                data = (directory / self.path[1:]).read_bytes()
            except FileNotFoundError:
                self.send_error(404)
                return
            self.send_data(data, content_type)

        def send_data(self, data, content_type):
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

    return ScreenHandler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8764)
    parser.add_argument("--seconds", type=int, default=120)
    parser.add_argument("--serial", help="ADB serial if more than one device is attached")
    parser.add_argument("--share-adb", action="store_true", help="allow the remote viewer to query read-only ADB device metadata")
    parser.add_argument("--test", action="store_true", help="stream a synthetic pattern instead of using ADB")
    args = parser.parse_args()
    if not 10 <= args.seconds <= 180:
        parser.error("--seconds must be between 10 and 180")
    for executable in ["ffmpeg"] if args.test else ["adb", "ffmpeg"]:
        if not shutil.which(executable):
            parser.error(f"{executable} was not found on PATH")
    adb = ["adb"] + (["-s", args.serial] if args.serial else [])
    if not args.test:
        subprocess.run([*adb, "get-state"], check=True)

    adb_probe = None
    if args.share_adb:
        adb_probe = (lambda: {"state": "synthetic-test"}) if args.test else (lambda: adb_status(adb))

    with TemporaryDirectory(prefix="k40-screen-") as temporary:
        directory = Path(temporary)
        key = secrets.token_urlsafe(24)
        with ThreadingHTTPServer(("127.0.0.1", args.port), handler_for(directory, key, adb_probe)) as server:
            Thread(target=server.serve_forever, daemon=True).start()
            print(f"Tunnel origin: http://127.0.0.1:{args.port}", flush=True)
            print(f"Temporary bearer code: {key}", flush=True)
            if not args.test:
                input("Press Enter when TFT is on screen and the tunnel URL is ready: ")
            options = [
                "-map", "0:v:0", "-an", "-f", "hls", "-hls_time", "2", "-hls_list_size", "10",
                "-hls_flags", "delete_segments+temp_file", "-hls_segment_filename", "chunk-%04d.ts", "index.m3u8",
            ]
            recorder = None
            try:
                if args.test:
                    capture = [
                        "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-re",
                        "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=20", "-t", str(args.seconds),
                        "-c:v", "libx264", "-preset", "ultrafast", "-g", "40", "-f", "h264", "pipe:1",
                    ]
                else:
                    capture = [
                        *adb, "exec-out", "screenrecord", "--time-limit", str(args.seconds),
                        "--bit-rate", "4000000", "--output-format=h264", "-",
                    ]
                recorder = subprocess.Popen(capture, stdout=subprocess.PIPE)
                source = ["-fflags", "+genpts", "-f", "h264", "-i", "pipe:0", "-c:v", "copy"]
                result = subprocess.run(
                    ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "warning", *source, *options],
                    stdin=recorder.stdout, cwd=directory,
                )
                capture_status = recorder.wait(timeout=5)
                if result.returncode or capture_status or not (directory / "index.m3u8").is_file():
                    raise SystemExit("No playable HLS output. Check ADB authorization and the FFmpeg output.")
                print("Recording ended. Remaining segments are available for 25 seconds.", flush=True)
                time.sleep(25)
            except KeyboardInterrupt:
                pass
            finally:
                if recorder is not None:
                    recorder.stdout.close()
                    if recorder.poll() is None:
                        recorder.terminate()
                    recorder.wait(timeout=5)
                server.shutdown()


if __name__ == "__main__":
    main()
