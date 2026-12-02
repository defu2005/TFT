"""Serve the RAM workbench over the loopback interface."""
import argparse
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import sqlite3
import shutil
from tempfile import TemporaryFile
from threading import Lock
from urllib.parse import parse_qs, urlsplit
import uuid
from zipfile import BadZipFile

from app_memory import app_maps, app_profile, package_catalog, scoped_device, valid_package
from debug_reader import PACKAGE
from fixture_history import history_bytes
from lldb_jobs import LldbJobs, MAX_REPORT as MAX_LLDB_REPORT
from mobile_pilot import Pilot, PilotError
from process_maps import inspect, processes
from owned_archive import COPY_CHUNK, export_snapshot, inspect_snapshot, snapshot_exists
from owned_diff import diff_snapshots
from snapshot_store import SnapshotStore, read_key
from owned_jobs import CaptureBusy, OwnedJobs
from owned_reader import device_catalog
from permission_probe import capture_permissions
from phone_window import PhoneWindow, default_scrcpy
from reader_access import debug_targets, reader_access
from root_app_reader import package_pins
from root_app_registry import RootAppRegistry

ROOT = Path(__file__).resolve().parents[4]
FRONTEND = Path(__file__).resolve().parents[1] / "frontend"
STATIC = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"), "/processes.js": ("processes.js", "text/javascript"), "/owned.js": ("owned.js", "text/javascript"), "/style.css": ("style.css", "text/css")}
REPORT = re.compile(r"/api/runs/([a-f0-9]{32})(/snapshot)?")
OWNED = "/api/owned"
OWNED_JOB = re.compile(OWNED + r"/([a-f0-9]{32})(/cancel|/session)?")
OWNED_SNAPSHOT = re.compile(OWNED + r"/([a-f0-9]{32})/snapshots/([a-f0-9]{32})(/download)?")
OWNED_DIFF = re.compile(OWNED + r"/([a-f0-9]{32})/diff/([a-f0-9]{32})/([a-f0-9]{32})(/download)?")
OWNED_PROFILE = re.compile(OWNED + r"/([a-f0-9]{32})/profile")
OWNED_VIDEO = re.compile(OWNED + r"/([a-f0-9]{32})/screen")
LLDB = f"{OWNED}/lldb"
LLDB_DETACH = re.compile(LLDB + r"/([a-f0-9]{32})/detach")
LLDB_REPORT = re.compile(LLDB + r"/([a-f0-9]{32})/stops/([0-9]{1,10})")
MAX_BODY = 4096
ROOT_APP_ACTION = re.compile(OWNED + r"/root-app-(catalog|details|register|unregister|verify|raw-authorize|raw-revoke)")


class Handler(BaseHTTPRequestHandler):
    def send_bytes(self, status, body, content_type, download=None):
        self.send_content_headers(status, len(body), content_type, download)
        self.wfile.write(body)

    def send_content_headers(self, status, size, content_type, download):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(size))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'")
        if download:
            self.send_header("Content-Disposition", f'attachment; filename="{download}"')
        self.end_headers()

    def send_json(self, data, status=200):
        self.send_bytes(status, json.dumps(data, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def allowed_host(self):
        if self.headers.get("Host") == self.server.host:
            return True
        self.send_json({"error": "Chỉ phục vụ qua địa chỉ loopback của ứng dụng."}, 403)
        return False

    def download_screen_recording(self, job_id):
        jobs = self.server.owned
        job = jobs.get(job_id)
        recording = (job or {}).get("screen_recording") or {}
        path = jobs.output / job_id / "screen.mkv"
        if (not job or job["state"] in {"PREPARING", "WAITING", "CAPTURING", "FINALIZING"}
                or recording.get("status") != "completed" or recording.get("file") != path.name
                or path.resolve() != jobs.output.resolve() / job_id / path.name
                or not path.is_file()):
            self.send_json({"error": "Không tìm thấy video đã hoàn tất."}, 404)
            return
        try:
            stream = path.open("rb")
        except FileNotFoundError:
            self.send_json({"error": "Không tìm thấy video đã hoàn tất."}, 404)
            return
        with stream:
            size = os.fstat(stream.fileno()).st_size
            if not size or size != recording.get("bytes"):
                self.send_json({"error": "Tệp video không khớp báo cáo phiên."}, 404)
                return
            self.send_content_headers(200, size, "video/x-matroska", f"screen-{job_id}.mkv")
            try:
                shutil.copyfileobj(stream, self.wfile, COPY_CHUNK)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def do_GET(self):
        if not self.allowed_host():
            return
        url = urlsplit(self.path)
        route = url.path
        try:
            if route in STATIC:
                name, content_type = STATIC[route]
                self.send_bytes(200, (FRONTEND / name).read_bytes(), content_type + "; charset=utf-8")
            elif route == "/api/device":
                pilot = self.server.pilot
                self.send_json({"device": pilot.check_device(), "regions": pilot.regions()})
            elif route == "/api/processes":
                self.send_json({"processes": processes(self.server.pilot)})
            elif route == "/api/runs":
                reports = sorted(self.server.output.glob("*/report.json"), key=lambda p: p.stat().st_mtime, reverse=True)
                rows = [json.loads(p.read_text(encoding="utf-8")) for p in reports[:30]]
                self.send_json([{k: v for k, v in row.items() if k != "samples"} for row in rows])
            elif route == OWNED:
                self.send_json({"job": self.server.owned.get()})
            elif route == LLDB:
                jobs = getattr(self.server, "lldb", None)
                self.send_json({"enabled": jobs is not None, "sessions": jobs.list() if jobs else []})
            elif lldb_report := LLDB_REPORT.fullmatch(route):
                path = self.server.output / "v2" / "lldb" / lldb_report[1] / f"stop-{lldb_report[2]}.json"
                if not path.is_file() or path.stat().st_size > MAX_LLDB_REPORT:
                    self.send_json({"error": "Chưa có evidence cho điểm dừng này."}, 404)
                else:
                    self.send_bytes(200, path.read_bytes(), "application/json", path.name)
            elif route == f"{OWNED}/storage":
                store = self.server.owned.snapshot_store
                self.send_json(dict(enabled=store is not None, **(store.status() if store else {}),
                                    history=store.history() if store else [],
                                    zip_history_bytes=history_bytes(self.server.owned.output),
                                    zip_history_limit_bytes=self.server.owned.archive_history_limit))
            elif route == f"{OWNED}/devices":
                self.send_json({"devices": device_catalog(self.server.pilot),
                                "targets": [{"id": "permission_probe", "label": "Mẫu quyền vùng nhớ"},
                                            *([{"id": "debug_process", "label": "Package debug đã cấu hình",
                                                "packages": sorted(self.server.owned.debug_packages)}]
                                              if self.server.owned.debug_packages else []),
                                            *([{"id": "root_owned_child", "label": "Root: tiến trình con của Lab"}]
                                              if self.server.owned.root_child_digest else []),
                                            *([{"id": "root_app_process", "label": "Root App Reader",
                                                "packages": sorted(self.server.owned.root_app_pins)}]
                                              if self.server.owned.root_app_digest else []),
                                            *([{"id": "perfetto_profile", "label": "Perfetto system counters"}]
                                              if self.server.owned.trace_processor else [])]})
            elif (match := OWNED_JOB.fullmatch(route)) and not match[2]:
                job = self.server.owned.get(match[1])
                self.send_json({"job": job}, 200 if job else 404)
            elif match and match[2] == "/session":
                job = self.server.owned.get(match[1])
                if not job or job["state"] in {"PREPARING", "WAITING", "CAPTURING", "FINALIZING"}:
                    self.send_json({"error": "Phiên chưa có báo cáo."}, 404)
                else:
                    self.send_bytes(200, json.dumps(job, ensure_ascii=False, indent=2).encode("utf-8"),
                                    "application/json", "session.json")
            elif match := OWNED_VIDEO.fullmatch(route):
                self.download_screen_recording(match[1])
            elif match := OWNED_PROFILE.fullmatch(route):
                report = self.server.owned.output / match[1] / "profile.json"
                if not report.is_file() or report.stat().st_size > 1024**2:
                    self.send_json({"error": "Không tìm thấy báo cáo Perfetto hợp lệ."}, 404)
                else:
                    self.send_bytes(200, report.read_bytes(), "application/json", "profile.json")
            elif match := OWNED_SNAPSHOT.fullmatch(route):
                archive = self.server.owned.output / match[1] / f"{match[2]}.tftsnap"
                store = self.server.owned.snapshot_store
                if not snapshot_exists(archive, store):
                    self.send_json({"error": "Không tìm thấy snapshot."}, 404)
                elif not archive.is_file() and match[3]:
                    with TemporaryFile(dir=store.root if store else archive.parent) as stream:
                        export_snapshot(archive, store, stream)
                        stream.seek(0)
                        self.send_content_headers(200, os.fstat(stream.fileno()).st_size, "application/zip", archive.name)
                        try:
                            shutil.copyfileobj(stream, self.wfile, COPY_CHUNK)
                        except (BrokenPipeError, ConnectionResetError):
                            pass
                elif match[3]:
                    with archive.open("rb") as stream:
                        self.send_content_headers(200, os.fstat(stream.fileno()).st_size, "application/zip", archive.name)
                        try:
                            shutil.copyfileobj(stream, self.wfile, COPY_CHUNK)
                        except (BrokenPipeError, ConnectionResetError):
                            pass
                elif url.query:
                    try:
                        query = parse_qs(url.query, strict_parsing=True, max_num_fields=2)
                        address, = query["address"]
                        offset, = query["offset"]
                        if not re.fullmatch(r"[a-f0-9]{1,16}", address) or not re.fullmatch(r"[0-9]{1,19}", offset):
                            raise ValueError
                        result = inspect_snapshot(archive, preview_limit=0, view=(int(address, 16), int(offset)), store=store)
                        self.send_json({"view": result["view"], "verified": result["verified"]})
                    except (ValueError, KeyError):
                        self.send_json({"error": "Địa chỉ hoặc offset không hợp lệ."}, 400)
                else:
                    self.send_json(inspect_snapshot(archive, store=store))
            elif match := OWNED_DIFF.fullmatch(route):
                directory = self.server.owned.output / match[1]
                left = directory / f"{match[2]}.tftsnap"
                right = directory / f"{match[3]}.tftsnap"
                store = self.server.owned.snapshot_store
                if not all(snapshot_exists(path, store) for path in (left, right)):
                    self.send_json({"error": "Không tìm thấy snapshot để so sánh."}, 404)
                else:
                    try:
                        diff = diff_snapshots(left, right, store=store)
                    except ValueError as exc:
                        self.send_json({"error": str(exc)}, 400)
                        return
                    if match[4]:
                        self.send_bytes(200, json.dumps(diff, indent=2).encode(), "application/json", "snapshot-diff.json")
                    else:
                        self.send_json(diff)
            elif match := REPORT.fullmatch(route):
                folder = self.server.output / match[1]
                if not (folder / "report.json").is_file():
                    self.send_json({"error": "Không tìm thấy lần đo."}, 404)
                elif match[2]:
                    self.send_bytes(200, (folder / "snapshot.bin").read_bytes(), "application/octet-stream", f"snapshot-{match[1]}.bin")
                else:
                    self.send_bytes(200, (folder / "report.json").read_bytes(), "application/json; charset=utf-8")
            else:
                self.send_json({"error": "Không tìm thấy đường dẫn."}, 404)
        except PilotError as exc:
            self.send_json({"error": str(exc)}, 503)
        except (BadZipFile, OSError, sqlite3.Error, KeyError, TypeError, ValueError):
            self.send_json({"error": "Không đọc được dữ liệu của lần đo."}, 500)

    def do_POST(self):
        if not self.allowed_host():
            return
        job_match = OWNED_JOB.fullmatch(self.path)
        cancelling = bool(job_match and job_match[2] == "/cancel")
        lldb_detach = LLDB_DETACH.fullmatch(self.path)
        lldb_action = self.path == LLDB or lldb_detach is not None
        owned = self.path == OWNED or cancelling or lldb_action
        root_app_action = ROOT_APP_ACTION.fullmatch(self.path)
        revoking = bool(root_app_action and root_app_action[1] in ("raw-revoke", "unregister"))
        manages_lock = owned or revoking
        if self.path not in ("/api/runs", "/api/process-maps", "/api/phone/connect",
                             f"{OWNED}/access", f"{OWNED}/debug-targets", f"{OWNED}/root-app-targets",
                             "/api/app-memory/packages", "/api/app-memory/profile", "/api/app-memory/maps") and not owned and not root_app_action:
            self.send_json({"error": "Không tìm thấy đường dẫn."}, 404)
            return
        if self.headers.get("Origin") != f"http://{self.server.host}" or self.headers.get_content_type() != "application/json":
            self.send_json({"error": "Yêu cầu cần đến từ giao diện cục bộ."}, 403)
            return
        if not manages_lock and not self.server.capture_lock.acquire(blocking=False):
            self.send_json({"error": "Đang có một lần đo chạy."}, 409)
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= MAX_BODY:
                raise ValueError("Yêu cầu vượt kích thước cho phép hoặc rỗng.")
            request = json.loads(self.rfile.read(size))
            if not isinstance(request, dict):
                raise ValueError("Yêu cầu cần là một đối tượng JSON.")
            if lldb_action:
                jobs = getattr(self.server, "lldb", None)
                if jobs is None:
                    raise ValueError("Máy chủ chưa cấu hình LLDB.")
                if lldb_detach:
                    if request:
                        raise ValueError("Yêu cầu detach không nhận thông số.")
                    accepted = jobs.detach(lldb_detach[1])
                    self.send_json({"accepted": accepted}, 202 if accepted else 404)
                else:
                    self.send_json({"session": jobs.start(request)}, 202)
                return
            if cancelling:
                if request:
                    raise ValueError("Yêu cầu dừng không nhận thông số.")
                accepted = self.server.owned.cancel(job_match[1])
                self.send_json({"accepted": accepted}, 202 if accepted else 404)
                return
            if owned:
                self.send_json({"job": self.server.owned.start(request)}, 202)
                return
            if self.path == f"{OWNED}/access":
                self.send_json(reader_access(self.server.pilot, request, self.server.owned.debug_packages))
                return
            if self.path == f"{OWNED}/debug-targets":
                self.send_json(debug_targets(self.server.pilot, request, self.server.owned.debug_packages))
                return
            if root_app_action:
                action = root_app_action[1]
                fields = {"device_id"} if action == "catalog" else {"device_id", "package"}
                if action in ("register", "raw-authorize"):
                    fields.update(("authorized", "apk_hashes"))
                if set(request) != fields or ("package" in fields and not valid_package(request["package"])):
                    raise ValueError("Yêu cầu danh mục hoặc đăng ký không hợp lệ.")
                registry = self.server.owned.root_app_registry
                device = scoped_device(self.server.pilot, request["device_id"])
                if action == "catalog":
                    self.send_json(registry.catalog(device))
                elif revoking:
                    self.send_json(self.server.owned.revoke_root_app(
                        device, request["device_id"], request["package"], action))
                else:
                    self.send_json(registry.action(device, request["package"], action,
                                                   request.get("authorized") is True, request.get("apk_hashes")))
                return
            if self.path == f"{OWNED}/root-app-targets":
                if set(request) != {"device_id", "package"} or not isinstance(request["package"], str):
                    raise ValueError("Chọn đúng một package Root App Reader.")
                owned_jobs = self.server.owned
                root_app = owned_jobs.root_app_reader(request["device_id"], request["package"])
                candidates = root_app.targets()
                if len(candidates) > 8:
                    raise ValueError("Root App Reader hỗ trợ tối đa tám PID của một package.")
                for candidate in candidates:
                    ticks, reason = (root_app.probe(candidate["pid"]) if candidate["uid"] == root_app.uid
                                     else (None, "unsupported_uid"))
                    candidate.update(start_ticks=ticks, memory_access=reason,
                                     inventory=root_app.inventories.get(candidate["pid"]))
                self.send_json(dict(package=root_app.package, execution_uid=0, target_uid=root_app.uid,
                                    selinux_context=root_app.context, processes=candidates,
                                    full_capture=root_app.version == "root-app-reader-v3"))
                return
            if self.path == "/api/app-memory/packages":
                self.send_json(package_catalog(self.server.pilot, request))
                return
            if self.path == "/api/app-memory/profile":
                self.send_json(app_profile(self.server.pilot, request))
                return
            if self.path == "/api/app-memory/maps":
                self.send_json(app_maps(self.server.pilot, request))
                return
            if self.path == "/api/phone/connect":
                self.send_json(self.server.phone.connect(self.server.pilot))
                return
            if self.path == "/api/process-maps":
                self.send_json(inspect(self.server.pilot, request.get("pid"), request.get("name")))
                return
            run_id = uuid.uuid4().hex
            staging = self.server.output / f".{run_id}"
            staging.mkdir()
            try:
                if request.get("kind") == "permissions":
                    report = capture_permissions(self.server.pilot, self.server.permission_probe, staging)
                else:
                    report = self.server.pilot.capture(
                        staging, request.get("region"), request.get("offset"),
                        request.get("length"), request.get("count"),
                    )
                report.update(id=run_id, time=datetime.now().astimezone().isoformat(),
                              device=self.server.pilot.check_device())
                (staging / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
                staging.rename(self.server.output / run_id)
            finally:
                if staging.exists():
                    shutil.rmtree(staging)
            self.send_json(report, 201)
        except ValueError as exc:
            self.send_json({"error": str(exc)}, 400)
        except PilotError as exc:
            self.send_json({"error": str(exc)}, 503)
        except CaptureBusy as exc:
            self.send_json({"error": str(exc)}, 409)
        except OSError:
            self.send_json({"error": "Không lưu được bằng chứng cục bộ."}, 500)
        finally:
            if not manages_lock:
                self.server.capture_lock.release()


def main():
    local = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local" / "share"))
    portable_adb = local / "Programs/tft-mobile-capture/platform-tools/adb.exe"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adb", default=str(portable_adb) if portable_adb.is_file() else "adb")
    parser.add_argument("--model", help="Optionally restrict devices by ro.product.device")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--archive-history-limit-mib", type=int,
                        help="Cap new ZIP captures by total retained ZIP history in MiB.")
    parser.add_argument("--snapshot-store", type=Path, help="Private incremental snapshot directory outside the repository.")
    parser.add_argument("--snapshot-store-key", type=Path, help="Private 32-byte AES-256 key outside the repository.")
    parser.add_argument("--snapshot-store-limit-mib", type=int,
                        help="Optional maximum SQLite snapshot database size in MiB; no automatic history deletion.")
    parser.add_argument("--output", type=Path, default=local / "tft-capture-evidence/ram-workbench")
    parser.add_argument("--permission-probe", type=Path, default=local / "tft-capture-evidence/ram-workbench-tools/permission-probe-arm64")
    parser.add_argument("--debug-reader", type=Path, help="Trusted local ARM64 debug reader binary.")
    parser.add_argument("--debug-package", action="append", default=[], help="Authorized debuggable package. Repeat to allow more.")
    parser.add_argument("--root-child-sha256", help="SHA-256 of the explicitly installed Lab-owned child helper.")
    parser.add_argument("--root-app-sha256", help="SHA-256 of the installed Root App Reader helper.")
    parser.add_argument("--root-app-package", action="append", default=[], metavar="PACKAGE=SHA256",
                        help="Independently approved APK digest set for raw access. Dashboard authorization is also required.")
    parser.add_argument("--root-app-approvals", type=Path,
                        help="Private file of independently approved APK digest sets for raw access.")
    parser.add_argument("--trace-processor", type=Path, help="Trusted locally installed native Perfetto Trace Processor.")
    parser.add_argument("--lldb", type=Path, help="Trusted local LLDB executable with embedded Python support.")
    parser.add_argument("--lldb-server-sha256", help="SHA-256 of the lldb-server packaged in authorized debug APKs.")
    parser.add_argument("--scrcpy", default=default_scrcpy(local))
    args = parser.parse_args()
    if args.archive_history_limit_mib is not None and not 1 <= args.archive_history_limit_mib <= 1024**2:
        parser.error("--archive-history-limit-mib requires 1..1048576")
    history_limit = None if args.archive_history_limit_mib is None else args.archive_history_limit_mib * 1024**2
    if bool(args.debug_reader) != bool(args.debug_package) or any(not PACKAGE.fullmatch(name) for name in args.debug_package):
        parser.error("--debug-reader requires one or more valid --debug-package names and vice versa")
    if args.root_child_sha256 and not re.fullmatch(r"[0-9a-f]{64}", args.root_child_sha256):
        parser.error("--root-child-sha256 must be 64 lowercase hexadecimal characters")
    try:
        approval_lines = list(args.root_app_package)
        if args.root_app_approvals:
            approvals = args.root_app_approvals.resolve()
            if approvals.is_relative_to(ROOT) or approvals.stat().st_size > 1024 * 1024:
                raise ValueError("Root app approval file must be bounded and outside the repository.")
            approval_lines.extend(line.strip() for line in approvals.read_text(encoding="utf-8-sig").splitlines()
                                  if line.strip() and not line.lstrip().startswith("#"))
        pins = package_pins(approval_lines)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    if (pins and not args.root_app_sha256) or (
            args.root_app_sha256 and not re.fullmatch(r"[a-f0-9]{64}", args.root_app_sha256)):
        parser.error("Approved Root App packages require a valid --root-app-sha256")
    if args.trace_processor and not args.trace_processor.is_file():
        parser.error("--trace-processor must be an existing local binary")
    if args.lldb or args.lldb_server_sha256:
        if (not args.lldb or not args.lldb.is_file() or not args.debug_reader or not args.debug_reader.is_file()
                or not re.fullmatch(r"[0-9a-f]{64}", args.lldb_server_sha256 or "")):
            parser.error("LLDB requires --lldb, --lldb-server-sha256 and the configured Android debug reader.")
    output = args.output.resolve()
    if output.is_relative_to(ROOT):
        parser.error("--output must be outside the repository")
    output.mkdir(parents=True, exist_ok=True)
    store = None
    if (args.snapshot_store_key or args.snapshot_store_limit_mib is not None) and not args.snapshot_store:
        parser.error("Snapshot store key or limit requires --snapshot-store")
    if args.snapshot_store:
        location = args.snapshot_store.resolve()
        if location.is_relative_to(ROOT):
            parser.error("--snapshot-store must be outside the repository")
        try:
            if args.snapshot_store_key and args.snapshot_store_key.resolve().is_relative_to(ROOT):
                raise ValueError("--snapshot-store-key must be outside the repository")
            key = read_key(args.snapshot_store_key) if args.snapshot_store_key else None
            limit = (args.snapshot_store_limit_mib * 1024**2
                     if args.snapshot_store_limit_mib is not None else None)
            store = SnapshotStore(location, key=key, max_database_bytes=limit)
        except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
            parser.error(str(exc))
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        server.host = f"127.0.0.1:{server.server_port}"
        server.output = output
        server.pilot = Pilot(args.adb, args.model)
        server.permission_probe = args.permission_probe.resolve()
        server.capture_lock = Lock()
        server.owned = OwnedJobs(output / "v2", server.pilot, server.permission_probe, server.capture_lock,
                                 debug_reader=args.debug_reader.resolve() if args.debug_reader else None,
                                 debug_packages=args.debug_package, root_child_digest=args.root_child_sha256,
                                 root_app_digest=args.root_app_sha256, root_app_pins=pins,
                                 root_app_registry=RootAppRegistry(output / "root-app-registry.json", pins),
                                 snapshot_store=store, archive_history_limit=history_limit,
                                 trace_processor=args.trace_processor.resolve() if args.trace_processor else None,
                                 scrcpy=args.scrcpy)
        server.lldb = LldbJobs(output / "v2" / "lldb", server.owned, args.lldb.resolve(),
                               args.lldb_server_sha256) if args.lldb else None
        server.phone = PhoneWindow(args.scrcpy, output / "scrcpy.log")
        print(f"http://{server.host}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            if server.lldb:
                server.lldb.close()
            server.owned.close()


if __name__ == "__main__":
    main()
