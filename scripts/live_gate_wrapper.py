"""Cong an toan cho tran Normal Live: chi bat dau khi may roi du lau, du RAM, cua so TFT dang o tien canh,
khong co screensaver/man hinh khoa; neu TFT chua o tien canh thi tu dua len truoc khi bat dau.

Dung dashboard co san (127.0.0.1:8765) qua scripts/live_normal_series.py. Khong tu nhap chuot,
khong doc key, khong ghi token ra log. Dung khi: co file STOP, 2 tran lien tiep
khong hoan thanh, hoac 3 lan loi truoc khi dashboard tao job moi.

Vi du: python scripts/live_gate_wrapper.py --state-dir <thu-muc-trang-thai> --max-hours 12 --max-matches 1
Lenh chay truc tiep cua nguoi dung (bo cong rang, RAM, screensaver va dem loi): them --manual
"""
import argparse
import ctypes
import ctypes.wintypes as wt
import datetime
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import live_normal_series as series  # noqa: E402

MIN_IDLE_MINUTES = 10.0
MIN_AVAILABLE_MB = 2048
MAX_CONSECUTIVE_FAILURES = 2
MAX_PRESTART_FAILURES = 3
IDLE_STATES = {"idle", "completed", "failed", "stopped"}
TFT_PROCESS = "tftclient-win64-shipping.exe"


class PreStartError(RuntimeError):
    """Loi truoc khi dashboard tao job moi: khong tinh vao luot trong ngay hay chuoi loi."""


class _LastInputInfo(ctypes.Structure):
    _fields_ = [("cbSize", wt.UINT), ("dwTime", wt.DWORD)]


class _MemoryStatusEx(ctypes.Structure):
    _fields_ = [("dwLength", wt.DWORD), ("dwMemoryLoad", wt.DWORD), ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]


_user32 = ctypes.windll.user32
_user32.GetForegroundWindow.restype = wt.HWND
_user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]


def idle_minutes() -> float:
    info = _LastInputInfo()
    info.cbSize = ctypes.sizeof(_LastInputInfo)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
        raise RuntimeError("GetLastInputInfo failed")
    return (ctypes.windll.kernel32.GetTickCount() - info.dwTime) / 60000.0


def available_mb() -> float:
    status = _MemoryStatusEx()
    status.dwLength = ctypes.sizeof(_MemoryStatusEx)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        raise RuntimeError("GlobalMemoryStatusEx failed")
    return status.ullAvailPhys / (1024 * 1024)


def is_tft_foreground(foreground: int, tft_pids: set[int]) -> bool:
    """Cua so tien canh thuoc client TFT khi PID cua no nam trong tap PID cua TFTClient."""
    return bool(tft_pids) and foreground in tft_pids


def decide(idle_min: float, ram_mb: float, ledger: dict, today: str, min_ram_mb: float = MIN_AVAILABLE_MB,
           blocked_by: str = "", manual: bool = False) -> tuple[str, str]:
    """Tra ve (hanh_dong, ly_do): 'stop', 'wait' hoac 'start'. Ly do khong chua so de log chi doi khi trang thai doi.

    manual=True (lenh chay truc tiep cua nguoi dung): bo cong rang, RAM va dem loi; van giu blocked_by.
    """
    if not manual and ledger.get("consecutive_failures", 0) >= MAX_CONSECUTIVE_FAILURES:
        return "stop", "hai tran lien tiep khong hoan thanh"
    if blocked_by:
        return "wait", blocked_by
    if manual:
        return "start", "lenh truc tiep: bo cong rang, RAM va dem loi"
    if ram_mb < min_ram_mb:
        return "wait", "RAM trong duoi nguong"
    if idle_min < MIN_IDLE_MINUTES:
        return "wait", "chua du 10 phut khong co input"
    return "start", "dat cac cong"


def _tasklist() -> dict[str, set[int]]:
    listing = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, timeout=20).stdout
    table: dict[str, set[int]] = {}
    for line in listing.splitlines():
        parts = [part.strip('"') for part in line.split('","')]
        if len(parts) >= 2 and parts[1].isdigit():
            table.setdefault(parts[0].lower(), set()).add(int(parts[1]))
    return table


def foreground_pid() -> int:
    handle = _user32.GetForegroundWindow()
    pid = wt.DWORD()
    _user32.GetWindowThreadProcessId(handle, ctypes.byref(pid))
    return pid.value


_WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
_kernel32 = ctypes.windll.kernel32
_user32.EnumWindows.argtypes = [_WNDENUMPROC, wt.LPARAM]
_user32.IsWindowVisible.argtypes = [wt.HWND]
_user32.GetWindowTextLengthW.argtypes = [wt.HWND]
_user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
_user32.IsIconic.argtypes = [wt.HWND]
_user32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
_user32.SetForegroundWindow.argtypes = [wt.HWND]
_user32.AttachThreadInput.argtypes = [wt.DWORD, wt.DWORD, wt.BOOL]
_kernel32.GetCurrentThreadId.restype = wt.DWORD
_TFT_TITLES = {"tft", "teamfight tactics"}


def choose_tft_window(handles: list[int]) -> int | None:
    """Chi chon khi dung mot cua sounder TFT; hai cua so cung khop thi khong chon (giong find_tft_hwnd)."""
    return handles[0] if len(handles) == 1 else None


def tft_windows(tft_pids: set[int]) -> list[int]:
    """Cua so hien thi co tieu de TFT, thuoc client TFT. Khong gui input, chi liet ke."""
    found: list[int] = []

    def visit(handle, _):
        if _user32.IsWindowVisible(handle):
            length = _user32.GetWindowTextLengthW(handle)
            buffer = ctypes.create_unicode_buffer(length + 1)
            _user32.GetWindowTextW(handle, buffer, length + 1)
            if buffer.value.strip().casefold() in _TFT_TITLES:
                pid = wt.DWORD()
                _user32.GetWindowThreadProcessId(handle, ctypes.byref(pid))
                if pid.value in tft_pids:
                    found.append(handle)
        return True

    _user32.EnumWindows(_WNDENUMPROC(visit), 0)
    return found


def _tft_pids() -> set[int]:
    return _tasklist().get(TFT_PROCESS, set())


def bring_tft_to_front() -> str:
    """Dua cua so TFT len tien canh. Tra ve '' neu thanh cong, neu khong thi tra ve ly do.

    Chi goi sau khi da du 10 phut roi va cac cong khac da qua. Khong gui phim hay chuot gia.
    """
    tft = _tft_pids()
    if not tft:
        return "chua thay client TFT dang chay"
    handle = choose_tft_window(tft_windows(tft))
    if handle is None:
        return "khong chon duoc dung mot cua so TFT"
    if _user32.IsIconic(handle):
        _user32.ShowWindow(handle, 9)  # SW_RESTORE
    _user32.SetForegroundWindow(handle)
    if not is_tft_foreground(foreground_pid(), tft):
        # Windows co the chan SetForegroundWindow; gan hang doi input vao thread dang tien canh roi thu lai.
        fg_thread = _user32.GetWindowThreadProcessId(_user32.GetForegroundWindow(), None)
        me = _kernel32.GetCurrentThreadId()
        _user32.AttachThreadInput(fg_thread, me, True)
        try:
            _user32.SetForegroundWindow(handle)
        finally:
            _user32.AttachThreadInput(fg_thread, me, False)
    time.sleep(2)
    if is_tft_foreground(foreground_pid(), tft):
        return ""
    return "Windows chua cho dua TFT len tien canh"


def blocking_reason(manual: bool = False) -> str:
    """Ly do tam dung neu co screensaver, man hinh khoa, hoac client TFT khong chay.

    manual=True bo qua screensaver; man hinh khoa va client TFT van duoc kiem.
    """
    table = _tasklist()
    if not manual and any(name.endswith(".scr") for name in table):
        return "screensaver dang chay"
    if "logonui.exe" in table:
        return "man hinh khoa dang hien"
    if not table.get(TFT_PROCESS):
        return "chua thay client TFT dang chay"
    return ""


def seed_ledger_from_series(series_root: Path, today: str) -> dict:
    """Doc cac thu muc series hom nay de dem so luot da bat dau va chuoi loi cuoi cung.

    Quy uoc: ket thuc 'audited' la verified; 'stopped' khi trang thai 'completed' la completed_unaudited;
    'stopped' khi trang thai 'stopped' la operator_stopped (dung tay, khong tinh loi, khong doi chuoi loi);
    con lai la failed.
    """
    stamp = today.replace("-", "")
    ledger = {"days": {}, "consecutive_failures": 0, "outcomes": [], "seeded_from": []}
    for folder in sorted(series_root.glob(f"live-series-{stamp}-*")):
        log = folder / "series.jsonl"
        if not log.is_file():
            continue
        events = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines() if line.strip()]
        starts = sum(1 for e in events if e.get("event") == "started")
        ledger["days"][today] = ledger["days"].get(today, 0) + starts
        last = events[-1] if events else {}
        if last.get("event") == "audited":
            outcome = "completed_verified"
        elif last.get("event") == "stopped" and last.get("state") == "completed":
            outcome = "completed_unaudited"
        elif last.get("event") == "stopped" and last.get("state") == "stopped":
            outcome = "operator_stopped"
        else:
            outcome = "failed"
        record_outcome(ledger, outcome)
        ledger["seeded_from"].append(folder.name)
    return ledger


def count_runs_today(runs_root: Path, today: str) -> int:
    """Dem run da vao game trong ngay theo gio may. Ten thu muc run la gio UTC.

    Bo qua run noi tiep (co 'resumed_normal_pilot') va run chua co lobby.jsonl (chua vao game).
    Dem tu thu muc run de bat ca tran khong nam trong series.
    """
    count = 0
    if not runs_root.is_dir():
        return 0
    for folder in runs_root.iterdir():
        match = re.match(r"live-(\d{14})-", folder.name)
        if not match:
            continue
        utc = datetime.datetime.strptime(match.group(1), "%Y%m%d%H%M%S").replace(tzinfo=datetime.timezone.utc)
        if utc.astimezone().date().isoformat() != today:
            continue
        lobby = folder / "lobby.jsonl"
        if not lobby.is_file():
            continue
        text = lobby.read_text(encoding="utf-8", errors="replace")
        if "resumed_normal_pilot" in text or "left_normal_lobby_after_accept" not in text:
            continue
        count += 1
    return count


def record_outcome(ledger: dict, outcome: str) -> dict:
    """outcome: 'completed_verified', 'completed_unaudited', 'operator_stopped' hoac 'failed'.

    Tran hoan thanh nhung chua audit (thieu key) van la thanh cong ve choi; chi 'failed' tinh vao chuoi loi.
    'operator_stopped' (dung tay hoac STOP) khong phai loi va khong reset chuoi loi.
    """
    if outcome == "failed":
        ledger["consecutive_failures"] = ledger.get("consecutive_failures", 0) + 1
    elif outcome != "operator_stopped":
        ledger["consecutive_failures"] = 0
    ledger.setdefault("outcomes", []).append(outcome)
    return ledger


def _load(path: Path) -> dict:
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    return {"days": {}, "consecutive_failures": 0, "outcomes": []}


def _save(path: Path, ledger: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(ledger, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def _log(path: Path, **event) -> None:
    event["time"] = datetime.datetime.now().isoformat(timespec="seconds")
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(event, ensure_ascii=False) + "\n")


def _run_one(stop_file: Path, log_path: Path, on_started) -> str:
    """Bat dau mot tran qua dashboard, cho ket thuc, tra ve outcome.

    on_started() chi duoc goi sau khi dashboard tra ve id job moi. Loi truoc do nem PreStartError.
    """
    try:
        status = series.request("/api/status")
    except Exception as error:
        raise PreStartError(f"doc trang thai that bai: {type(error).__name__}") from error
    previous = status["live"]
    if previous.get("state") not in IDLE_STATES:
        _log(log_path, event="skipped_dashboard_busy", state=previous.get("state"))
        return "skipped"
    try:
        series.request("/api/live/start", status["token"])
        job = series.request("/api/status")["live"]
    except Exception as error:
        raise PreStartError(f"bat dau that bai: {type(error).__name__}") from error
    identifier = job.get("id")
    if not identifier or identifier == previous.get("id"):
        raise PreStartError("dashboard khong tra ve job moi")
    on_started()
    _log(log_path, event="started", run=identifier)
    while job.get("state") in series.ACTIVE:
        if stop_file.exists() and job["state"] != "stopping":
            current = series.request("/api/status")
            if current["live"].get("id") == identifier and current["live"].get("state") in {"starting", "running"}:
                series.request("/api/live/stop", current["token"])
        time.sleep(10)
        job = series.request("/api/status")["live"]
    result = job.get("result") or {}
    finished = job.get("state") == "completed" and result.get("reason") == "match_result_confirmed"
    audit = series.classify_match(job) if finished else None
    verdict = series.audit_verdict(job) if finished else None
    if job.get("state") == "stopped":
        outcome = "operator_stopped"
    else:
        outcome = ("completed_verified" if audit else "completed_unaudited") if finished else "failed"
    _log(log_path, event="finished", run=identifier, state=job.get("state"), reason=result.get("reason"),
         placement=result.get("placement"), outcome=outcome, auditVerdict=verdict)
    return outcome


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--state-dir", type=Path, required=True)
    parser.add_argument("--max-hours", type=float, default=12.0)
    parser.add_argument("--poll-seconds", type=float, default=30.0)
    parser.add_argument("--min-ram-mb", type=float, default=MIN_AVAILABLE_MB)
    parser.add_argument("--max-matches", type=int, default=1,
                        help="so tran toi da cho lan chay nay (khong con gioi han theo ngay)")
    parser.add_argument("--series-root", type=Path,
                        default=Path(os.environ.get("LOCALAPPDATA", ".")) / "tft-coach")
    parser.add_argument("--skip-idle-once", action="store_true",
                        help="mien cong may roi 10 phut cho dung mot lan start dau tien (cac cong khac giu nguyen)")
    parser.add_argument("--manual", action="store_true",
                        help="lenh chay truc tiep cua nguoi dung: bo cong rang, RAM, screensaver va dem loi; "
                             "giu man hinh khoa, TFT, STOP, gioi han focus va gioi han truoc khi bat dau")
    parser.add_argument("--runs-root", type=Path,
                        default=Path(os.environ.get("LOCALAPPDATA", ".")) / "tft-coach" / "live-normal-matches")
    args = parser.parse_args()
    try:
        _run(args)
    except BaseException as error:  # loi ngoai du kien hoac Ctrl+C: van de lai mot dong exit
        _log(args.state_dir / "gate-log.jsonl", event="exit",
             reason=f"loi ngoai du kien: {type(error).__name__}", matches=None)
        raise


def _run(args: argparse.Namespace) -> None:
    state_dir = args.state_dir
    ledger_path = state_dir / "ledger.json"
    log_path = state_dir / "gate-log.jsonl"
    stop_file = state_dir / "STOP"
    today = datetime.date.today().isoformat()
    if not ledger_path.is_file():
        seeded = seed_ledger_from_series(args.series_root, today)
        _save(ledger_path, seeded)
        _log(log_path, event="seeded", folders=seeded["seeded_from"], startsToday=seeded["days"].get(today, 0),
             consecutiveFailures=seeded["consecutive_failures"])
    if args.manual:
        _log(log_path, event="manual_gates_waived", waived=["idle", "ram", "screensaver", "failure_stop"])
    deadline = time.time() + args.max_hours * 3600
    exit_reason = "het gio chay"
    last_reason = None
    matches_this_run = 0
    prestart_failures = 0
    focus_attempts = 0
    skip_idle_pending = args.skip_idle_once
    while time.time() < deadline:
        if stop_file.exists():
            _log(log_path, event="stop_file")
            exit_reason = "stop_file"
            break
        if matches_this_run >= args.max_matches:
            _log(log_path, event="stop", reason="da du so tran cho lan chay nay")
            exit_reason = "da du so tran cho lan chay nay"
            break
        ledger = _load(ledger_path)
        today = datetime.date.today().isoformat()
        counted = count_runs_today(args.runs_root, today)
        ledger.setdefault("days", {})[today] = max(ledger["days"].get(today, 0), counted)
        _save(ledger_path, ledger)
        idle, ram = idle_minutes(), available_mb()
        idle_for_gate = float("inf") if skip_idle_pending else idle
        action, reason = decide(idle_for_gate, ram, ledger, today, args.min_ram_mb,
                                blocked_by=blocking_reason(manual=args.manual), manual=args.manual)
        if action == "stop":
            _log(log_path, event="stop", reason=reason)
            exit_reason = reason
            break
        if action == "wait":
            if reason != last_reason:
                _log(log_path, event="waiting", reason=reason, idleMinutes=round(idle, 1), availableMb=round(ram))
                last_reason = reason
            time.sleep(args.poll_seconds)
            continue
        if not is_tft_foreground(foreground_pid(), _tft_pids()):
            focus_failure = bring_tft_to_front()
            if focus_failure:
                focus_attempts += 1
                if focus_attempts >= 3:
                    _log(log_path, event="stop", reason="khong dua duoc TFT len tien canh sau 3 lan")
                    exit_reason = "khong dua duoc TFT len tien canh sau 3 lan"
                    break
                if focus_failure != last_reason:
                    _log(log_path, event="waiting", reason=focus_failure)
                    last_reason = focus_failure
                time.sleep(args.poll_seconds)
                continue
        focus_attempts = 0
        if skip_idle_pending:
            _log(log_path, event="idle_gate_waived", idleMinutes=round(idle, 2))
            skip_idle_pending = False
        last_reason = None

        def count_start() -> None:
            current = _load(ledger_path)
            day = datetime.date.today().isoformat()
            current.setdefault("days", {})[day] = current.get("days", {}).get(day, 0) + 1
            _save(ledger_path, current)

        try:
            outcome = _run_one(stop_file, log_path, count_start)
        except PreStartError as error:
            prestart_failures += 1
            _log(log_path, event="prestart_error", message=str(error)[:200], count=prestart_failures)
            if prestart_failures >= MAX_PRESTART_FAILURES:
                _log(log_path, event="stop", reason="3 lan loi truoc khi dashboard tao job")
                exit_reason = "3 lan loi truoc khi dashboard tao job"
                break
            time.sleep(args.poll_seconds)
            continue
        except Exception as error:  # sau khi job da bat dau: tinh la mot tran that bai
            outcome = "failed"
            _log(log_path, event="error", kind=type(error).__name__, message=str(error)[:300])
        if outcome == "skipped":
            time.sleep(args.poll_seconds)
            continue
        prestart_failures = 0
        matches_this_run += 1
        current = _load(ledger_path)
        record_outcome(current, outcome)
        _save(ledger_path, current)
    _log(log_path, event="exit", reason=exit_reason, matches=matches_this_run)


if __name__ == "__main__":
    main()
