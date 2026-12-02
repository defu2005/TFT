#!/usr/bin/env python3
"""
TFT RAM probe (chỉ đọc).

Chỉ mở tiến trình với PROCESS_QUERY_INFORMATION | PROCESS_VM_READ và đọc bộ nhớ.
Không ghi vào tiến trình game.

Chế độ:
  --check        kiểm tra tiến trình và quyền đọc
  --interactive  quét tương tác: nhập tên trường (gold/hp/level/stage) rồi giá trị hiện tại.
                 Khi còn một địa chỉ: lưu <trường>_addr. Khi lọc còn 2–8 địa chỉ: lưu <trường>_addrs,
                 giá trị chỉ được dùng khi mọi địa chỉ cùng đọc ra một giá trị.
                 Mọi offset kèm PID và thời điểm tạo tiến trình.
  --live         ghi captures/ram-state.json mỗi chu kỳ (mặc định 250 ms)
  --reset        xóa ứng viên đã quét (captures/ram-candidates.json)
  --float-fields danh sách trường đọc theo float32 (ví dụ 'hp,level'); mặc định int32. Được lưu vào <trường>_enc.

Mã thoát:
  --check        0 khi sẵn sàng (kể cả chưa có offset); 1 khi không mở được tiến trình, không có vùng RW,
                 không đọc được, offset cũ, hoặc trường đã khóa sẽ là null (không đọc được / ngoài khoảng).
  --interactive  1 khi không mở/đọc được tiến trình (chưa chạy, sai PID, thiếu quyền).
  --float-fields sai thoát 2 (mọi chế độ).
  --live         chạy vô hạn; không thoát khi lỗi đọc (ghi open-failed vào file trạng thái).

--pid N ghi đè việc tìm tiến trình TFTClient (dùng để test với tiến trình giả).
"""

import os
import sys
import json

# Tiếng Việt có dấu: console Windows có thể dùng cp1252/cp437. Một lần print lỗi mã hoá sẽ làm chết daemon --live,
# nên buộc stdout/stderr dùng UTF-8 và thay ký tự không in được thay vì dừng.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
import time
import struct
import argparse
import ctypes
from array import array
from ctypes import wintypes
import psutil

kernel32 = ctypes.windll.kernel32

# Khai báo kiểu tường minh: mặc định ctypes trả về int 32-bit, sẽ cắt cụt handle và địa chỉ 64-bit.
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.CloseHandle.restype = wintypes.BOOL
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.VirtualQueryEx.restype = ctypes.c_size_t
kernel32.VirtualQueryEx.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]
kernel32.ReadProcessMemory.restype = wintypes.BOOL
kernel32.ReadProcessMemory.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]

PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_VM_READ = 0x0010
MEM_COMMIT = 0x1000
PAGE_READWRITE = 0x04
PAGE_EXECUTE_READWRITE = 0x40
PAGE_NOACCESS = 0x01
PAGE_GUARD = 0x100

PROCESS_NAME = "tftclient-win64-shipping"
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
CAPTURES = os.path.join(ROOT, "captures")
DEFAULT_OFFSETS = os.path.join(CAPTURES, "ram-offsets.json")
DEFAULT_OUTPUT = os.path.join(CAPTURES, "ram-state.json")
CANDIDATES_FILE = os.path.join(CAPTURES, "ram-candidates.json")

# Khoảng giá trị hợp lệ. Ngoài khoảng này coi như đọc sai và trả về null.
RANGES = {
    "gold": (0, 1000),
    "hp": (0, 100),
    "level": (1, 10),
    "stage": (1, 7),
}
CREATE_TIME_TOLERANCE_S = 1.0
MAX_PERSIST_CANDIDATES = 50_000  # trần ứng viên cho MỖI trường; vượt trần thì trường đó không được ghi ra file
MAX_AGREE_ADDRS = 8  # lọc còn 2..8 địa chỉ thì lưu <trường>_addrs và chỉ dùng khi chúng đồng ý
MIN_CONFIRM_VALUES = 2  # live chỉ phát một trường sau khi thấy ít nhất này số giá trị khác nhau trong phiên


class MEMORY_BASIC_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("BaseAddress", ctypes.c_void_p),
        ("AllocationBase", ctypes.c_void_p),
        ("AllocationProtect", wintypes.DWORD),
        ("Alignment1", wintypes.DWORD),
        ("RegionSize", ctypes.c_size_t),
        ("State", wintypes.DWORD),
        ("Protect", wintypes.DWORD),
        ("Type", wintypes.DWORD),
        ("Alignment2", wintypes.DWORD),
    ]


def find_tft_pid():
    for p in psutil.process_iter(["pid", "name"]):
        name = (p.info["name"] or "").lower()
        if PROCESS_NAME in name:
            return p.info["pid"]
    return None


def resolve_pid(override):
    return override if override else find_tft_pid()


def process_create_time(pid):
    return psutil.Process(pid).create_time()


def open_process(pid):
    handle = kernel32.OpenProcess(PROCESS_QUERY_INFORMATION | PROCESS_VM_READ, False, pid)
    if not handle:
        raise PermissionError(f"Không thể mở tiến trình PID {pid}. Mã lỗi: {kernel32.GetLastError()}")
    return handle


def read_memory_bytes(handle, address, size):
    buf = (ctypes.c_char * size)()
    bytes_read = ctypes.c_size_t()
    ok = kernel32.ReadProcessMemory(handle, ctypes.c_void_p(address), buf, size, ctypes.byref(bytes_read))
    if not ok or bytes_read.value != size:
        return None
    return bytes(buf[: bytes_read.value])


INT32 = "int32"
FLOAT32 = "float32"
ENCODINGS = (INT32, FLOAT32)


def pack_value(val, enc):
    """Mã hoá giá trị thành 4 byte little-endian theo kiểu số của trường."""
    if enc == FLOAT32:
        return struct.pack("<f", float(val))
    return struct.pack("<i", int(val))


def unpack_value(raw, enc):
    """Giải mã 4 byte. Với float32 chỉ nhận số nguyên hữu hạn (game hiển thị số nguyên); còn lại trả về None."""
    if enc == FLOAT32:
        f = struct.unpack("<f", raw)[0]
        return int(f) if f.is_integer() else None
    return struct.unpack("<i", raw)[0]


def filter_candidates(handle, addrs, target_val, enc=INT32):
    """Lọc ứng viên: đọc mỗi trang 4 KB một lần. Ứng viên đã tăng dần từ lượt quét nên không sắp lại (tránh tạo list 4M phần tử)."""
    target_bytes = pack_value(target_val, enc)
    out = []
    page_base = None
    page = None
    for a in addrs:
        base = a & ~0xFFF
        if base != page_base:
            page = read_memory_bytes(handle, base, 0x1000)
            page_base = base
        if page is None:
            continue
        off = a - base
        if page[off:off + 4] == target_bytes:
            out.append(a)
    return out


def is_scan_region(mbi):
    """Vùng được quét: Committed, không GUARD/NOACCESS, và RW. Dùng chung cho scan_value và --check để số liệu khớp nhau."""
    readable = mbi.State == MEM_COMMIT and not (mbi.Protect & (PAGE_GUARD | PAGE_NOACCESS))
    return readable and mbi.Protect in (PAGE_READWRITE, PAGE_EXECUTE_READWRITE)


def scan_value(handle, target_val, enc=INT32, candidate_addrs=None):
    """Quét giá trị căn 4 byte (int32 hoặc float32). Nếu có candidate_addrs thì chỉ đọc lại các địa chỉ đó.
    Kết quả quét đầy đủ là array('Q') để không tốn bộ nhớ cho list Python khi số khớp rất lớn."""
    if candidate_addrs is not None:
        return filter_candidates(handle, candidate_addrs, target_val, enc)

    target_bytes = pack_value(target_val, enc)
    matches = array("Q")
    mbi = MEMORY_BASIC_INFORMATION()
    address = 0
    chunk_size = 256 * 1024
    buf = (ctypes.c_char * chunk_size)()
    bytes_read = ctypes.c_size_t()
    overlap = len(target_bytes) - 1

    while kernel32.VirtualQueryEx(handle, ctypes.c_void_p(address), ctypes.byref(mbi), ctypes.sizeof(mbi)):
        if is_scan_region(mbi):
            curr = mbi.BaseAddress or 0
            region_end = curr + mbi.RegionSize
            while curr + len(target_bytes) <= region_end:
                to_read = min(region_end - curr, chunk_size)
                last = curr + to_read >= region_end
                # Mỗi chunk chỉ nhận khớp bắt đầu trong phần "sở hữu" của nó, để không đếm trùng vùng chồng lấn.
                owned = to_read if last else to_read - overlap
                if kernel32.ReadProcessMemory(handle, ctypes.c_void_p(curr), buf, to_read, ctypes.byref(bytes_read)):
                    data = bytes(buf[: bytes_read.value])
                    # Căn 4 tính theo địa chỉ tuyệt đối: chunk có thể bắt đầu ở vị trí lệch căn.
                    idx = data.find(target_bytes, ((curr + 3) & ~3) - curr)
                    while idx != -1 and idx < owned:
                        a = curr + idx
                        if a % 4 == 0:
                            matches.append(a)
                        # Bước tới vị trí căn 4 kế tiếp sau khớp (không quét lại từng byte trên vùng toàn 0).
                        idx = data.find(target_bytes, ((a + 4) & ~3) - curr)
                if last:
                    break
                curr += owned

        address = (mbi.BaseAddress or 0) + mbi.RegionSize
        if address >= 0x7FFFFFFFFFFF:
            break

    return matches


def load_json(path, default):
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save_json(path, data, indent=2):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=indent)
    os.replace(tmp, path)


def same_process(config, pid, create_time):
    return config.get("pid") == pid and abs(config.get("process_create_time", 0) - create_time) <= CREATE_TIME_TOLERANCE_S


def write_field_offsets(offsets_path, pid, create_time, field, new_entries):
    """Thay các khóa offset của một trường (<trường>_addr, <trường>_addrs) bằng new_entries.
    Giữ các trường khác nếu file thuộc cùng tiến trình; khác tiến trình thì bắt đầu lại từ đầu."""
    existing = load_json(offsets_path, {})
    offsets = {"pid": pid, "process_create_time": create_time}
    if same_process(existing, pid, create_time):
        offsets.update({k: v for k, v in existing.items() if k.endswith(("_addr", "_addrs", "_enc"))})
    for suffix in ("_addr", "_addrs", "_enc"):
        offsets.pop(f"{field}{suffix}", None)
    offsets.update(new_entries)
    save_json(offsets_path, offsets)


def parse_float_fields(text):
    """Chuỗi như 'hp,level' thành tập trường dùng float32. Tên trường lạ thì báo lỗi ngay."""
    fields = {f.strip().lower() for f in (text or "").split(",") if f.strip()}
    unknown = fields - set(RANGES)
    if unknown:
        raise ValueError(f"Trường không hợp lệ trong --float-fields: {', '.join(sorted(unknown))}")
    return fields


def record_reading(handle, pid, create_time, offsets_path, candidates, field, val, enc=INT32):
    """Quét lần đầu hoặc lọc lại cho một trường; cập nhật candidates và offset.
    candidates[field] = {"enc": kiểu số, "addrs": ứng viên}. Đổi kiểu số giữa chừng thì quét lại từ đầu.
    Trả về số địa chỉ còn lại (-1 nếu từ chối giá trị 0 ở lượt quét đầu)."""
    if enc not in ENCODINGS:
        raise ValueError(f"Kiểu số không hỗ trợ: {enc}")
    prev = candidates.get(field)
    if prev is not None and prev["enc"] != enc:
        print(f"Kiểu số của {field} đổi từ {prev['enc']} sang {enc}: quét lại từ đầu.")
        candidates.pop(field, None)
        prev = None
    if prev is None and val == 0:
        print("Giá trị 0 xuất hiện rất nhiều trong bộ nhớ; hãy quét bằng một giá trị khác 0.")
        return -1
    is_filter = prev is not None

    t0 = time.time()
    if not is_filter:
        print(f"Quét toàn bộ bộ nhớ Committed RW cho {field} = {val} ({enc})...")
        found = scan_value(handle, val, enc)
    else:
        print(f"Lọc {len(prev['addrs'])} địa chỉ cho {field} = {val} ({enc})...")
        found = scan_value(handle, val, enc, candidate_addrs=prev["addrs"])
    print(f"Xong sau {time.time() - t0:.2f}s: còn {len(found)} địa chỉ.")

    if len(found) == 0:
        print(f"Không còn địa chỉ nào khớp cho {field}. Chạy lại với --reset nếu cần.")
        candidates.pop(field, None)
        # Địa chỉ đã bị bác bỏ không còn trong file offset (nếu cùng tiến trình).
        if same_process(load_json(offsets_path, {}), pid, create_time):
            write_field_offsets(offsets_path, pid, create_time, field, {})
        return 0

    candidates[field] = {"enc": enc, "addrs": found}
    if len(found) <= 20:
        for addr in found:
            print(f"  -> {hex(addr)}")

    # Lưu ứng viên theo từng trường: trường vượt trần không được ghi nhưng không chặn các trường khác.
    persisted = {
        k: {"enc": v["enc"], "addrs": [int(a) for a in v["addrs"]]}
        for k, v in candidates.items() if len(v["addrs"]) <= MAX_PERSIST_CANDIDATES
    }
    if len(persisted) < len(candidates):
        skipped = sorted(set(candidates) - set(persisted))
        print(f"(Trường {', '.join(skipped)} vượt {MAX_PERSIST_CANDIDATES} ứng viên: không ghi ra file, giữ trong phiên này.)")
    save_json(CANDIDATES_FILE, {"pid": pid, "create_time": create_time, "fields": persisted}, indent=None)

    # Trường float32 ghi thêm <trường>_enc để lần đọc live giải mã đúng kiểu.
    enc_entry = {f"{field}_enc": enc} if enc != INT32 else {}
    if len(found) == 1:
        write_field_offsets(offsets_path, pid, create_time, field, {f"{field}_addr": hex(found[0]), **enc_entry})
        print(f"[THÀNH CÔNG] {field} = {hex(found[0])} ({enc}), đã lưu vào {offsets_path}")
    elif is_filter and len(found) <= MAX_AGREE_ADDRS:
        addrs = [hex(a) for a in found]
        write_field_offsets(offsets_path, pid, create_time, field, {f"{field}_addrs": addrs, **enc_entry})
        print(f"[CHƯA CHỐT] {field} còn {len(found)} địa chỉ, đã lưu vào {offsets_path}. Giá trị chỉ dùng khi chúng đồng ý.")
    return len(found)


def load_session_candidates(pid, create_time):
    """Ứng viên chỉ hợp lệ với đúng tiến trình đang chạy; khác PID hoặc thời điểm tạo thì quét lại từ đầu."""
    saved = load_json(CANDIDATES_FILE, {})
    if saved.get("pid") != pid or abs(saved.get("create_time", 0) - create_time) > CREATE_TIME_TOLERANCE_S:
        return {}
    fields = {}
    for field, entry in saved.get("fields", {}).items():
        # File cũ (danh sách địa chỉ trần, chưa có kiểu số) không dùng được: trường đó được quét lại.
        if not isinstance(entry, dict):
            continue
        fields[field] = {"enc": entry.get("enc", INT32), "addrs": array("Q", entry.get("addrs", []))}
    return fields


def interactive_scan(offsets_path, pid_override, float_fields=frozenset()):
    pid = resolve_pid(pid_override)
    if not pid:
        print("[RAM Probe] TFTClient-Win64-Shipping.exe chưa chạy. Mở game và vào trận trước.", file=sys.stderr)
        sys.exit(1)
    try:
        create_time = process_create_time(pid)
    except psutil.Error as e:
        print(f"[RAM Probe] Không đọc được tiến trình PID {pid}: {e}", file=sys.stderr)
        sys.exit(1)
    print(f"[RAM Probe] TFT Client PID {pid}, tạo lúc {create_time:.0f}")

    handle = open_process(pid)
    try:
        candidates = load_session_candidates(pid, create_time)

        while True:
            field = input("\nTrường (gold/hp/level/stage, q để thoát): ").strip().lower()
            if field == "q":
                break
            if field not in RANGES:
                print("Trường không hợp lệ.")
                continue
            try:
                val = int(input(f"Giá trị {field} hiện tại: ").strip())
            except ValueError:
                print("Vui lòng nhập một số nguyên.")
                continue

            enc = FLOAT32 if field in float_fields else INT32
            record_reading(handle, pid, create_time, offsets_path, candidates, field, val, enc)
    finally:
        kernel32.CloseHandle(handle)


def reset_candidates():
    if os.path.exists(CANDIDATES_FILE):
        os.remove(CANDIDATES_FILE)
    print("[RAM Probe] Đã xóa ứng viên.")


def read_field_detail(handle, config, field):
    """Đọc một trường theo cấu hình. Trả về (giá trị hoặc None, lý do hoặc None).
    Lý do khi lỗi: no-offset, unreadable, disagree."""
    if config.get(f"{field}_addrs"):
        addrs = [int(a, 16) for a in config[f"{field}_addrs"]]
    elif config.get(f"{field}_addr"):
        addrs = [int(config[f"{field}_addr"], 16)]
    else:
        return None, "no-offset"
    enc = config.get(f"{field}_enc", INT32)
    values = []
    for a in addrs:
        raw = read_memory_bytes(handle, a, 4)
        if raw is None:
            return None, "unreadable"
        value = unpack_value(raw, enc)
        if value is None:
            return None, "unreadable"
        values.append(value)
    if len(set(values)) != 1:
        return None, "disagree"
    return values[0], None


def read_field(handle, config, field):
    """Giá trị của một trường (None nếu không đọc được)."""
    return read_field_detail(handle, config, field)[0]


def build_state(handle, config, pid, create_time, seen=None):
    """Đọc các trường đã cấu hình. Trường không đọc được, ngoài khoảng, hoặc các địa chỉ không đồng ý thì là null.

    seen: dict {trường: tập giá trị đã thấy} trong phiên live hiện tại. Khi truyền vào, một trường chỉ được phát
    sau khi đã thấy ít nhất MIN_CONFIRM_VALUES giá trị khác nhau (chứng minh địa chỉ thật sự theo dõi thay đổi).
    Lý do từng trường nằm trong state["reasons"]; None nghĩa là giá trị được phát."""
    state = {"ts": time.time(), "pid": pid, "gold": None, "hp": None, "level": None, "stage": None, "shop": None, "reasons": {}}
    if not any(k.endswith(("_addr", "_addrs")) for k in config):
        state["error"] = "no-offsets"
        return state
    if not same_process(config, pid, create_time):
        state["error"] = "offsets-stale"
        return state

    for field, (lo, hi) in RANGES.items():
        value, reason = read_field_detail(handle, config, field)
        if value is not None and not (lo <= value <= hi):
            value, reason = None, "out-of-range"
        if value is not None and seen is not None:
            confirmed = seen.setdefault(field, set())
            if len(confirmed) < MIN_CONFIRM_VALUES:
                confirmed.add(value)
            if len(confirmed) < MIN_CONFIRM_VALUES:
                value, reason = None, "unconfirmed"
        state[field] = value
        state["reasons"][field] = reason
    return state


def live_reader(offsets_path, output_path, interval_ms, pid_override):
    print(f"[RAM Live] chu kỳ {interval_ms} ms, ghi vào {output_path}")
    if not os.path.exists(offsets_path):
        print(f"[RAM Live] Chưa có {offsets_path}. Chạy --interactive trước. Vẫn ghi trạng thái rỗng.", file=sys.stderr)

    handle = None
    attached = None  # (pid, create_time)
    seen = {}  # giá trị đã thấy theo trường, reset mỗi lần gắn vào tiến trình mới
    try:
        while True:
            config = load_json(offsets_path, {})
            pid = resolve_pid(pid_override)
            if not pid:
                if handle:
                    kernel32.CloseHandle(handle)
                    handle = None
                    attached = None
                state = {"ts": time.time(), "pid": None, "gold": None, "hp": None, "level": None, "stage": None, "shop": None, "error": "game-not-running"}
            else:
                try:
                    create_time = process_create_time(pid)
                    if attached != (pid, create_time):
                        if handle:
                            kernel32.CloseHandle(handle)
                        handle = open_process(pid)
                        attached = (pid, create_time)
                        seen = {}
                        print(f"[RAM Live] Gắn vào PID {pid}. Trường sẽ null cho tới khi thấy {MIN_CONFIRM_VALUES} giá trị khác nhau.")
                    state = build_state(handle, config, pid, create_time, seen)
                except (PermissionError, psutil.Error) as e:
                    if handle:
                        kernel32.CloseHandle(handle)
                    handle = None
                    attached = None
                    state = {"ts": time.time(), "pid": pid, "gold": None, "hp": None, "level": None, "stage": None, "shop": None, "error": f"open-failed: {e}"}

            try:
                save_json(output_path, state, indent=None)
            except OSError as e:
                # Lỗi ghi tạm thời (file đang bị đọc) không được làm dừng daemon.
                print(f"[RAM Live] Không ghi được {output_path}: {e}", file=sys.stderr)
            time.sleep(interval_ms / 1000.0)
    finally:
        if handle:
            kernel32.CloseHandle(handle)


def walk_committed_rw(handle, sample_size=8):
    """Đếm vùng quét được (is_scan_region) và tổng dung lượng; trả về (số vùng, tổng byte, tối đa sample_size địa chỉ nền đầu tiên)."""
    mbi = MEMORY_BASIC_INFORMATION()
    address = 0
    count = 0
    total = 0
    samples = []
    while kernel32.VirtualQueryEx(handle, ctypes.c_void_p(address), ctypes.byref(mbi), ctypes.sizeof(mbi)):
        if is_scan_region(mbi):
            count += 1
            total += mbi.RegionSize
            if len(samples) < sample_size:
                samples.append(mbi.BaseAddress or 0)
        address = (mbi.BaseAddress or 0) + mbi.RegionSize
        if address >= 0x7FFFFFFFFFFF:
            break
    return count, total, samples


def field_status(handle, config, pid, create_time):
    """Trạng thái offset từng trường: chưa có, cũ (PID/thời điểm khác), hoặc đã khóa kèm kiểu số và giá trị hiện đọc được."""
    lines = []
    if not any(k.endswith(("_addr", "_addrs")) for k in config):
        return ["chưa có offset nào: chạy --interactive"], "none"
    if not same_process(config, pid, create_time):
        return ["offset cũ (PID hoặc thời điểm tạo khác): cần quét lại"], "stale"
    status = "ok"
    for field, (lo, hi) in RANGES.items():
        if not (config.get(f"{field}_addr") or config.get(f"{field}_addrs")):
            lines.append(f"{field}: chưa khóa")
            continue
        enc = config.get(f"{field}_enc", INT32)
        n = len(config.get(f"{field}_addrs") or [config.get(f"{field}_addr")])
        value = read_field(handle, config, field)
        # Cùng quy tắc với build_state: None hoặc ngoài khoảng thì live sẽ ghi null, nên preflight phải báo lỗi.
        if value is None:
            lines.append(f"{field}: khóa {n} địa chỉ, kiểu {enc}, GIÁ TRỊ SẼ LÀ NULL (không đọc được hoặc các địa chỉ không đồng ý)")
            status = "bad"
        elif not lo <= value <= hi:
            lines.append(f"{field}: khóa {n} địa chỉ, kiểu {enc}, đọc hiện tại = {value}, GIÁ TRỊ SẼ LÀ NULL (ngoài khoảng {lo}–{hi})")
            status = "bad"
        else:
            lines.append(f"{field}: khóa {n} địa chỉ, kiểu {enc}, đọc hiện tại = {value}")
    return lines, status


def check(offsets_path, pid_override):
    """Kiểm tra trước khi chạy: mở tiến trình, đọc được vùng nhớ, offset còn đúng. Trả về mã thoát (0 hoặc 1)."""
    pid = resolve_pid(pid_override)
    if not pid:
        print("[RAM Probe] TFTClient-Win64-Shipping.exe chưa chạy. Mở game và vào trận trước.")
        return 1
    try:
        create_time = process_create_time(pid)
        handle = open_process(pid)
    except (PermissionError, psutil.Error) as e:
        print(f"[RAM Probe] PID {pid}: không mở được ({e})")
        return 1

    ok = True
    try:
        count, total, samples = walk_committed_rw(handle)
        print(f"[RAM Probe] PID {pid}: {count} vùng Committed RW, tổng {total / (1024 * 1024):.1f} MB.")
        if count == 0 or not samples:
            print("[RAM Probe] Không có vùng Committed RW nào.")
            ok = False
        else:
            # Vùng có thể đổi giữa lúc duyệt và lúc đọc nên thử vài vùng; chỉ coi là bị chặn khi tất cả đều lỗi.
            readable_at = next((b for b in samples if read_memory_bytes(handle, b, 4) is not None), None)
            if readable_at is None:
                print(f"[RAM Probe] Đọc thử {len(samples)} vùng đầu đều thất bại. Có thể bị chặn.")
                ok = False
            else:
                print(f"[RAM Probe] Đọc thử {hex(readable_at)}: thành công.")

        lines, status = field_status(handle, load_json(offsets_path, {}), pid, create_time)
        for line in lines:
            print(f"  {line}")
        if status in ("stale", "bad"):
            ok = False
    finally:
        kernel32.CloseHandle(handle)

    if not ok:
        print("[RAM Probe] Chưa sẵn sàng (xem dòng trên).")
        return 1
    if status == "none":
        print("[RAM Probe] Sẵn sàng để quét (chưa có offset).")
    else:
        print("[RAM Probe] Sẵn sàng.")
    return 0


def main():
    parser = argparse.ArgumentParser(description="TFT RAM probe (chỉ đọc)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--interactive", action="store_true")
    mode.add_argument("--live", action="store_true")
    mode.add_argument("--reset", action="store_true")
    parser.add_argument("--offsets", default=DEFAULT_OFFSETS)
    parser.add_argument("--output", default=DEFAULT_OUTPUT)
    parser.add_argument("--interval", type=int, default=250)
    parser.add_argument("--pid", type=int, default=None, help="Ghi đè PID (để test)")
    parser.add_argument("--float-fields", default="", help="Các trường đọc theo float32, ví dụ 'hp,level' (mặc định int32)")
    args = parser.parse_args()

    try:
        float_fields = parse_float_fields(args.float_fields)
    except ValueError as e:
        print(f"[RAM Probe] {e}", file=sys.stderr)
        sys.exit(2)

    try:
        if args.live:
            live_reader(args.offsets, args.output, args.interval, args.pid)
        elif args.reset:
            reset_candidates()
        elif args.check:
            sys.exit(check(args.offsets, args.pid))
        else:
            interactive_scan(args.offsets, args.pid, float_fields)
    except (PermissionError, psutil.Error) as e:
        print(f"[RAM Probe] Lỗi: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
