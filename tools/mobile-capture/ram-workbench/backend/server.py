"""Serve the RAM workbench over the loopback interface."""
import argparse
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import shutil
from threading import Lock
from urllib.parse import urlsplit
import uuid

from mobile_pilot import Pilot, PilotError
from process_maps import inspect, processes
from permission_probe import capture_permissions
from process_snapshot import capture_process_snapshot
from phone_window import PhoneWindow, default_scrcpy

ROOT = Path(__file__).resolve().parents[4]
FRONTEND = Path(__file__).resolve().parents[1] / "frontend"
STATIC = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"), "/processes.js": ("processes.js", "text/javascript"), "/style.css": ("style.css", "text/css")}
REPORT = re.compile(r"/api/runs/([a-f0-9]{32})(/snapshot)?")
MAX_BODY = 4096


class Handler(BaseHTTPRequestHandler):
    def send_bytes(self, status, body, content_type, download=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'")
        if download:
            self.send_header("Content-Disposition", f'attachment; filename="{download}"')
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, data, status=200):
        self.send_bytes(status, json.dumps(data, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def send_snapshot(self, path, download):
        # Process ranges can be much larger than a synthetic sample. Stream them.
        with path.open("rb") as stream:
            size = os.fstat(stream.fileno()).st_size
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(size))
            self.send_header("Content-Disposition", f'attachment; filename="{download}"')
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
            self.end_headers()
            shutil.copyfileobj(stream, self.wfile, 64 * 1024)

    def allowed_host(self):
        if self.headers.get("Host") == self.server.host:
            return True
        self.send_json({"error": "Chỉ phục vụ qua địa chỉ loopback của ứng dụng."}, 403)
        return False

    def do_GET(self):
        if not self.allowed_host():
            return
        route = urlsplit(self.path).path
        try:
            if route in STATIC:
                name, content_type = STATIC[route]
                self.send_bytes(200, (FRONTEND / name).read_bytes(), content_type + "; charset=utf-8")
            elif route in ("/api/device", "/api/processes"):
                # Bootstrap loads the catalog and process list concurrently.
                # Queue read-only device requests rather than failing one of them.
                if not self.server.capture_lock.acquire(timeout=30):
                    self.send_json({"error": "Đang có một thao tác trên thiết bị. Hãy thử lại khi hoàn tất."}, 409)
                    return
                try:
                    if route == "/api/device":
                        response = {"device": self.server.pilot.model, "regions": self.server.pilot.regions()}
                    else:
                        response = {"processes": processes(self.server.pilot)}
                finally:
                    self.server.capture_lock.release()
                self.send_json(response)
            elif route == "/api/runs":
                reports = sorted(
                    (path for path in self.server.output.glob("*/report.json")
                     if re.fullmatch(r"[a-f0-9]{32}", path.parent.name)),
                    key=lambda path: path.stat().st_mtime, reverse=True,
                )
                rows = [json.loads(p.read_text(encoding="utf-8")) for p in reports[:30]]
                self.send_json([{k: v for k, v in row.items() if k not in ("samples", "segments")} for row in rows])
            elif match := REPORT.fullmatch(route):
                folder = self.server.output / match[1]
                if not (folder / "report.json").is_file():
                    self.send_json({"error": "Không tìm thấy lần đo."}, 404)
                elif match[2]:
                    self.send_snapshot(folder / "snapshot.bin", f"snapshot-{match[1]}.bin")
                else:
                    self.send_bytes(200, (folder / "report.json").read_bytes(), "application/json; charset=utf-8")
            else:
                self.send_json({"error": "Không tìm thấy đường dẫn."}, 404)
        except PilotError as exc:
            self.send_json({"error": str(exc)}, 503)
        except (OSError, ValueError):
            self.send_json({"error": "Không đọc được dữ liệu của lần đo."}, 500)

    def do_POST(self):
        if not self.allowed_host():
            return
        if self.path not in ("/api/runs", "/api/process-maps", "/api/phone/connect"):
            self.send_json({"error": "Không tìm thấy đường dẫn."}, 404)
            return
        if self.headers.get("Origin") != f"http://{self.server.host}" or self.headers.get_content_type() != "application/json":
            self.send_json({"error": "Yêu cầu cần đến từ giao diện cục bộ."}, 403)
            return
        if not self.server.capture_lock.acquire(blocking=False):
            self.send_json({"error": "Đang có một lần đo chạy."}, 409)
            return
        status = 200
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= MAX_BODY:
                raise ValueError("Yêu cầu vượt kích thước cho phép hoặc rỗng.")
            request = json.loads(self.rfile.read(size))
            if not isinstance(request, dict):
                raise ValueError("Yêu cầu cần là một đối tượng JSON.")
            if self.path == "/api/phone/connect":
                response = self.server.phone.connect(self.server.pilot)
            elif self.path == "/api/process-maps":
                response = inspect(self.server.pilot, request.get("pid"), request.get("name"))
            else:
                response = self.capture_run(request)
                status = 201
        except ValueError as exc:
            response, status = {"error": str(exc)}, 400
        except PilotError as exc:
            response, status = {"error": str(exc)}, 503
        except OSError:
            response, status = {"error": "Không lưu được bằng chứng cục bộ."}, 500
        finally:
            self.server.capture_lock.release()
        # The next UI action may start as soon as the response reaches it.
        self.send_json(response, status)

    def capture_run(self, request):
        kind = request.get("kind")
        if kind not in (None, "pilot", "permissions", "process"):
            raise ValueError("Loại snapshot không hợp lệ.")
        run_id = uuid.uuid4().hex
        staging = self.server.output / f".{run_id}"
        staging.mkdir()
        try:
            if kind == "process":
                report = capture_process_snapshot(
                    self.server.pilot, self.server.process_snapshot, staging, request,
                )
            elif kind == "permissions":
                report = capture_permissions(self.server.pilot, self.server.permission_probe, staging)
            else:
                report = self.server.pilot.capture(
                    staging, request.get("region"), request.get("offset"),
                    request.get("length"), request.get("count"),
                )
            report.update(id=run_id, time=datetime.now().astimezone().isoformat(), device=self.server.pilot.model)
            (staging / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            staging.rename(self.server.output / run_id)
            return report
        finally:
            if staging.exists():
                shutil.rmtree(staging)


def main():
    local = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local" / "share"))
    portable_adb = local / "Programs/tft-mobile-capture/platform-tools/adb.exe"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adb", default=str(portable_adb) if portable_adb.is_file() else "adb")
    parser.add_argument("--model", default="ares", help="expected ro.product.device")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--output", type=Path, default=local / "tft-capture-evidence/ram-workbench")
    parser.add_argument("--permission-probe", type=Path, default=local / "tft-capture-evidence/ram-workbench-tools/permission-probe-arm64")
    parser.add_argument("--process-snapshot", type=Path, default=local / "tft-capture-evidence/ram-workbench-tools/process-snapshot-arm64", help="ARM64 helper for reading selected process memory")
    parser.add_argument("--scrcpy", default=default_scrcpy(local))
    args = parser.parse_args()
    output = args.output.resolve()
    if output.is_relative_to(ROOT):
        parser.error("--output must be outside the repository")
    output.mkdir(parents=True, exist_ok=True)
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        server.host = f"127.0.0.1:{server.server_port}"
        server.output = output
        server.pilot = Pilot(args.adb, args.model)
        server.permission_probe = args.permission_probe.resolve()
        server.process_snapshot = args.process_snapshot.resolve()
        server.capture_lock = Lock()
        server.phone = PhoneWindow(args.scrcpy, output / "scrcpy.log")
        print(f"http://{server.host}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
