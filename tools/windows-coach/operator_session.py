"""Local operator session controller. It can request proof or read-only capture."""
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
from threading import Event
import time
from uuid import uuid4

from processes import ProcessGroup, python_console

PINS = {
    "runner": "744ed1d9c5319c2aae17abceb0d847205eb1a72c",
    "producer": "f70c4f61995e94f7b97f17e605ddc12696d522c2",
    "scorer": "add2b7e9f309be255c6e2ee3725e038f0c889aa4",
}
REMOTE = "https://github.com/defu2005/TFT.git"
HARNESS = Path("test/harness/windows-buy-loop")


class SessionError(Exception):
    pass


class Stopped(SessionError):
    pass


@dataclass(frozen=True)
class Window:
    hwnd: int
    pid: int
    title: str
    origin: tuple
    size: tuple
    dpi: float

    def identity(self):
        return {"hwnd": self.hwnd, "pid": self.pid, "title": self.title}


def windows():
    if os.name != "nt":
        return []
    try:
        import ctypes
        from ctypes import wintypes
        import win32gui
        import win32process
    except ImportError as error:
        raise SessionError("Cần pywin32 để đọc danh sách cửa sổ Windows.") from error
    user = ctypes.windll.user32
    user.SetThreadDpiAwarenessContext.argtypes = (ctypes.c_void_p,)
    user.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
    user.GetDpiForWindow.argtypes = (wintypes.HWND,)
    user.GetDpiForWindow.restype = wintypes.UINT
    old = user.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
    if not old:
        raise SessionError("Không đọc được geometry theo pixel vật lý.")
    found = []

    def visit(hwnd, _):
        try:
            title = win32gui.GetWindowText(hwnd)
            if win32gui.IsWindowVisible(hwnd) and not win32gui.IsIconic(hwnd) and "tft" in title.casefold():
                _, _, width, height = win32gui.GetClientRect(hwnd)
                origin = win32gui.ClientToScreen(hwnd, (0, 0))
                dpi = user.GetDpiForWindow(hwnd)
                if width > 0 and height > 0 and dpi:
                    found.append(Window(hwnd, win32process.GetWindowThreadProcessId(hwnd)[1],
                                        title, tuple(origin), (width, height), dpi * 100 / 96))
        except win32gui.error:
            pass  # A window can close between enumeration and inspection.

    try:
        win32gui.EnumWindows(visit, None)
    finally:
        user.SetThreadDpiAwarenessContext(old)
    return found


def json_file(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path, document):
    path = Path(path)
    payload = json.dumps(document, ensure_ascii=False, indent=2) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def jsonl(path):
    if not path.is_file():
        return []
    # A producer may still be appending the final line.
    return [json.loads(line) for line in path.read_bytes().split(b"\n")[:-1] if line.strip()]


def sha256(path):
    with path.open("rb") as source:
        digest = hashlib.sha256()
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def approved_profile(profile_path, window, slot, confirmed, inventory=windows):
    if not profile_path:
        raise SessionError("Chọn hồ sơ hiệu chỉnh đã được duyệt.")
    if window is None or window not in inventory():
        raise SessionError("Cửa sổ TFT đã đổi hoặc không còn hiển thị. Hãy tải lại danh sách.")
    if not confirmed:
        raise SessionError("Xác nhận phiên luyện tập được phép và layout đang dùng.")
    try:
        config = json_file(profile_path)
        approval, decision = config["profileApproval"], config["decision"]
        layout = approval["layout"]
        if (not isinstance(approval["reference"], str) or not approval["reference"].strip()
                or layout["backend"] != "screen" or layout["patch"] != decision["patch"]
                or layout["clientOriginPx"] != list(window.origin)
                or layout["clientSizePx"] != list(window.size)
                or layout["dpiScalePercent"] != window.dpi or not 0 < layout["uiScalePercent"]
                or decision["purchaseMode"] != "visible_bench" or len(decision["priorities"]) != 1
                or decision.get("rollContext")):
            raise SessionError("Hồ sơ không khớp patch, layout hoặc chế độ BUY đã duyệt.")
        if type(slot) is not int or not 1 <= slot <= 5:
            raise SessionError("Chọn ô BUY từ 1 đến 5.")
        center = config["slotCentersPx"][slot - 1]
        if (len(config["slotCentersPx"]) != 5 or not isinstance(center, list) or len(center) != 2
                or any(type(n) is not int or not 0 <= n < size for n, size in zip(center, window.size))):
            raise SessionError("Tọa độ ô BUY chưa được hiệu chỉnh cho vùng client.")
        profile_dir = profile_path.resolve().parent
        for key, label in (("hud", "HUD"), ("context", "Context")):
            try:
                entry = approval[key]
                rel_path = entry["path"]
                if (
                    not isinstance(rel_path, str)
                    or not rel_path.strip()
                    or Path(rel_path).anchor
                    or Path(rel_path).is_absolute()
                ):
                    raise ValueError("Đường dẫn không hợp lệ")
                source = (profile_dir / rel_path).resolve()
                if profile_dir not in source.parents or not source.is_file():
                    raise ValueError("Đường dẫn nằm ngoài thư mục hồ sơ")
                if sha256(source) != entry["sha256"]:
                    raise ValueError("SHA-256 không khớp")
                entry["path"] = str(source)
            except (KeyError, TypeError, OSError, ValueError) as error:
                raise SessionError(f"Profile {label} lỗi. Chọn lại hồ sơ đã duyệt có file {label} hợp lệ. ({error})") from error
        producer = {"window": window.identity(), "profileApproval": approval, "decision": decision}
        runner = {**window.identity(), "clientSize": list(window.size), "slotCenter": center, "slot": slot,
                  "unitId": next(iter(decision["priorities"])), "stateRevision": 1, "capture": "screen"}
        return producer, runner
    except (KeyError, TypeError, IndexError, OSError, ValueError) as error:
        raise SessionError(f"Hồ sơ hiệu chỉnh không dùng được. Chọn lại hồ sơ JSON đã duyệt. ({error})") from error


def suggest(events, wall_ms, simulation):
    card = None
    for row in events:
        if row.get("type") == "suggestion" and row.get("action") == "buy":
            expected = "replay" if simulation else "screen"
            if row.get("source") == expected:
                card = row
        elif row.get("type") == "invalidate" and card and (
                row.get("suggestionFrame") == card["at"]["frame"]
                and row.get("stateRevision", card["stateRevision"]) == card["stateRevision"]):
            card = None
    if card and not simulation:
        deadline = card["emittedAtMs"] + card["validUntilMediaMs"] - card["emittedAtMediaMs"]
        if not card["emittedAtMs"] <= wall_ms < deadline:
            return None
    return card


class Operation:
    def __init__(self, store, notify, inventory=windows):
        self.store = store
        self.notify = notify
        self.inventory = inventory
        self.cancel = Event()
        self.processes = None
        self.env = os.environ.copy()
        # #79 starts its worker as "python"; use this application's Python.
        self.env["PATH"] = str(Path(python_console()).parent) + os.pathsep + self.env.get("PATH", "")
        self.env["PYTHONUTF8"] = "1"
        self.env["GIT_TERMINAL_PROMPT"] = "0"
        self.last_card = None

    def stop(self):
        self.cancel.set()

    def check_cancel(self):
        if self.cancel.is_set():
            raise Stopped("Phiên đã dừng.")

    def launch(self, args, log, stdin=b""):
        self.check_cancel()
        return self.processes.launch(args, log, env=self.env, stdin=stdin)

    def wait(self, process, log, timeout=90, poll=None):
        end = time.monotonic() + timeout
        while process.poll() is None:
            self.check_cancel()
            if time.monotonic() >= end:
                raise SessionError("Tiến trình vượt thời gian chờ.")
            if poll:
                poll()
            self.cancel.wait(0.05)
        self.check_cancel()
        if process.returncode:
            lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
            raise SessionError(lines[-1][:450] if lines else f"Tiến trình thoát mã {process.returncode}.")
        if poll:
            poll()

    def run(self, args, log, timeout=90):
        self.wait(self.launch(args, log), log, timeout)

    def components(self, log, fetch):
        monorepo_root = Path(__file__).resolve().parents[2]
        force_remote = self.env.get("TFT_COACH_FORCE_REMOTE_PINS", "").strip().lower() in ("1", "true", "yes")
        if (
            not force_remote
            and (monorepo_root / HARNESS).is_dir()
            and (monorepo_root / "src").is_dir()
        ):
            return {"runner": monorepo_root, "producer": monorepo_root, "scorer": monorepo_root}
        git = shutil.which("git", path=self.env["PATH"])
        if not git:
            raise SessionError("Cần Git để chuẩn bị và xác minh các checkout.")
        cache = self.store / "components"
        cache.mkdir(parents=True, exist_ok=True)
        resolved = {}
        for name, sha in PINS.items():
            target = cache / sha
            if not target.is_dir():
                if not fetch:
                    raise SessionError("Chọn Chuẩn bị pipeline để tải các thành phần đã ghim.")
                self.notify("status", f"Đang chuẩn bị {name}…")
                with tempfile.TemporaryDirectory(prefix=f"{name}-", dir=cache) as tmp:
                    repo = Path(tmp) / "repo"
                    self.run([git, "init", "-q", repo], log)
                    self.run([git, "-C", repo, "fetch", "-q", "--depth=1", REMOTE, sha], log, 180)
                    self.run([git, "-C", repo, "checkout", "-q", "--detach", sha], log, 120)
                    repo.rename(target)
            check = cache / f"{name}-pin.log"
            check.unlink(missing_ok=True)
            self.run([git, "-C", target, "rev-parse", "HEAD"], check)
            if check.read_text(encoding="utf-8").strip() != sha:
                raise SessionError(f"Checkout {name} không khớp SHA đã ghim.")
            check.unlink()
            self.run([git, "-C", target, "status", "--porcelain"], check)
            if check.read_text(encoding="utf-8").strip():
                raise SessionError(f"Checkout {name} có thay đổi. Dùng component chuẩn trong thư mục dữ liệu.")
            resolved[name] = target
        return resolved

    def prerequisites(self, log, live=False):
        names = ["node", "ffmpeg", "ffprobe"] + (["tesseract"] if live else [])
        tools = {name: shutil.which(name, path=self.env["PATH"]) for name in names}
        missing = [name for name, resolved in tools.items() if not resolved]
        if missing:
            raise SessionError("Thiếu công cụ: " + ", ".join(missing))
        imports = "import PIL, win32gui" if live else "import PIL"
        self.run([python_console(), "-B", "-c", imports], log)
        with tempfile.TemporaryDirectory(prefix="tft-pre-") as tmp:
            probe = Path(tmp) / "probe.mkv"
            self.run([tools["ffmpeg"], "-hide_banner", "-v", "error", "-y", "-f", "lavfi", "-i",
                      "color=s=16x16:d=0.04", "-frames:v", "1", "-c:v", "ffv1", probe], log)
            self.run([tools["ffprobe"], "-hide_banner", "-v", "error", "-show_entries",
                      "stream=codec_name", "-of", "default=nw=1:nk=1", probe], log)

    def update_card(self, directory, simulation):
        card = suggest(jsonl(directory / "events.jsonl"), time.time_ns() // 1_000_000, simulation)
        if card != self.last_card:
            self.last_card = card
            self.notify("card", card)

    def validate_profiles(self, producer_root, config, log):
        args = [python_console(), "-B", Path(__file__).with_name("profile_preflight.py"), producer_root]
        payload = json.dumps(config).encode("utf-8")
        self.wait(self.launch(args, log, stdin=payload), log, timeout=15)

    def simulation(self, parts, directory, log):
        runner = parts["runner"] / HARNESS
        checkpoint = directory / "checkpoint"
        self.notify("status", "Đang dựng thẻ mô phỏng…")
        self.run(["node", runner / "produce_external_fixture.mjs", parts["producer"], checkpoint], log)
        self.update_card(checkpoint, True)
        self.notify("status", "Đang chấm bộ bằng chứng mô phỏng…")
        self.run([python_console(), "-B", runner / "prove_external_buy.py", "--checkpoint", checkpoint,
                  "--scorer-root", parts["scorer"], "--out", directory / "proof"], log)
        row, = jsonl(directory / "proof" / "dry-run.verdict.jsonl")
        if row["verdict"] != "not_dispatched":
            raise SessionError("Kết quả dry-run không đúng.")
        return row["verdict"]

    def read_only(self, parts, directory, log, configs):
        producer_cfg, runner_cfg = configs
        runner = parts["runner"] / HARNESS
        paths = {name: directory / name for name in ("producer.json", "runner.json", "events.jsonl", "renderer.jsonl")}
        write_json(paths["producer.json"], producer_cfg)
        write_json(paths["runner.json"], runner_cfg)
        paths["events.jsonl"].touch()
        bundle = directory / "bundle"
        runner_log = directory / "runner.log"
        rp = self.launch([python_console(), "-B", runner / "run.py", "--config", paths["runner.json"],
                          "--events", paths["events.jsonl"], "--out", bundle, "--arm-delay", "5",
                          "--renderer-timings", paths["renderer.jsonl"]], runner_log)
        self.notify("status", "Đưa cửa sổ TFT lên trước trong 5 giây.")
        limit = time.monotonic() + 15
        while "ARMED" not in runner_log.read_text(encoding="utf-8", errors="replace").splitlines():
            self.check_cancel()
            if rp.poll() is not None:
                self.wait(rp, runner_log)
                raise SessionError("Runner kết thúc trước ARMED.")
            if time.monotonic() >= limit:
                raise SessionError("Runner không phát ARMED.")
            self.cancel.wait(0.04)
        self.notify("status", "Đang đọc HUD và chờ thẻ.")
        pp = self.launch(["node", parts["producer"] / "scripts/produce-set19-buy-smoke.js",
                          "--windows-read-only", "--config", paths["producer.json"], "--events", paths["events.jsonl"],
                          "--timings", paths["renderer.jsonl"], "--runner-timeline", bundle / "timeline.jsonl"],
                         directory / "producer.log", stdin=b"ARMED\n")
        def poll():
            if pp.poll() not in (None, 0):
                self.wait(pp, directory / "producer.log")
            self.update_card(directory, False)

        self.wait(rp, runner_log, 18, poll)
        self.wait(pp, directory / "producer.log", 5)
        timeline = jsonl(bundle / "timeline.jsonl")
        if not timeline or not all(isinstance(row, dict) for row in timeline) or timeline[-1].get("outcome") != "dry_run" or any(
                row.get("type") in ("input_attempt", "input_sent") for row in timeline):
            raise SessionError("Runner không tạo được bằng chứng dry-run.")
        self.run([python_console(), "-B", runner / "export_scorer.py", "--bundle", bundle,
                  "--out", directory / "scorer.jsonl"], log)
        verdict = directory / "verdicts.jsonl"
        self.run(["node", parts["scorer"] / "scripts/score-set19-simulator.js", "--log", directory / "scorer.jsonl",
                  "--clip", bundle / "game.mkv"], verdict)
        row, = jsonl(verdict)
        if row["verdict"] != "not_dispatched":
            raise SessionError("Kết quả phiên chỉ đọc không đúng.")
        return row["verdict"]

    def perform(self, task, *, mode="simulation", profile=None, window=None, slot=1, confirmed=False):
        directory = None
        state = "failed"
        started = datetime.now(timezone.utc).isoformat()
        message = ""
        verdict = None
        cfg = None
        try:
            if task not in ("prepare", "check", "start"):
                raise SessionError(f"Tác vụ không hợp lệ: {task}")
            if mode not in ("simulation", "read_only"):
                raise SessionError(f"Chế độ không hợp lệ: {mode}")
            self.store.mkdir(parents=True, exist_ok=True)
            tool_config = self.store / "tool-folders.json"
            if tool_config.is_file():
                folders = json_file(tool_config)
                if not isinstance(folders, list) or not all(isinstance(item, str) for item in folders):
                    raise SessionError("Cấu hình thư mục công cụ không hợp lệ.")
                self.env["PATH"] += os.pathsep + os.pathsep.join(folders)
            self.processes = ProcessGroup()
            if mode == "read_only" and task != "prepare":
                cfg = approved_profile(profile, window, slot, confirmed, self.inventory)
            log = self.store / "operator.log"
            parts = self.components(log, fetch=task == "prepare")
            self.prerequisites(log, live=mode == "read_only" and task != "prepare")
            if cfg is not None:
                self.validate_profiles(parts["producer"], cfg[0], log)
            self.check_cancel()
            if task == "start":
                directory = self.store / "sessions" / uuid4().hex
                directory.mkdir(parents=True)
                self.notify("evidence", directory)
                log = directory / "operator.log"
                if mode == "read_only" and cfg is None:
                    raise SessionError("Hồ sơ hiệu chỉnh không dùng được. Chọn lại hồ sơ JSON đã duyệt.")
                verdict = self.simulation(parts, directory, log) if cfg is None else self.read_only(parts, directory, log, cfg)
                message = "Hoàn tất · " + verdict
            else:
                message = "Pipeline đã sẵn sàng."
            state = "passed"
        except Stopped:
            state, message = "stopped", "Đã dừng và đóng tiến trình phiên."
        except (SessionError, OSError, ValueError, KeyError) as error:
            message = str(error)
        finally:
            try:
                if self.processes:
                    self.processes.close()
                if directory:
                    write_json(directory / "operator-manifest.json", {
                        "schemaVersion": "tft.coach.operator.v1", "live": "NOT_RUN",
                        "mode": mode, "status": state, "message": message, "verdict": verdict, "pins": PINS,
                        "startedAt": started, "finishedAt": datetime.now(timezone.utc).isoformat(),
                        "window": asdict(window) if cfg and window else None,
                        "files": sorted(str(file.relative_to(directory)) for file in directory.rglob("*") if file.is_file()),
                    })
            except (OSError, TimeoutError) as error:
                state, message = "failed", f"Không hoàn tất dọn phiên: {error}"
            self.notify("finished", (state, message))
