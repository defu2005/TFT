#!/usr/bin/env python3
"""
TFT Offset Finder (không tương tác). Dùng lại toàn bộ logic của probe-ram.py.

Cách dùng:
Lần 1: python scripts/find-offsets.py --gold 2 --hp 100 --level 2
Lần 2 (khi vàng đổi): python scripts/find-offsets.py --gold 4
Xóa ứng viên: python scripts/find-offsets.py --reset

Mọi ứng viên và offset đều gắn với PID và thời điểm tạo tiến trình; game khởi động lại thì phải quét lại.
"""

import argparse
import importlib.util
import os

# probe-ram.py có dấu gạch ngang nên không import được bằng câu lệnh import thông thường.
_spec = importlib.util.spec_from_file_location(
    "probe_ram", os.path.join(os.path.dirname(os.path.abspath(__file__)), "probe-ram.py")
)
probe = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(probe)


def main():
    parser = argparse.ArgumentParser(description="TFT Offset Finder (không tương tác)")
    parser.add_argument("--gold", type=int)
    parser.add_argument("--hp", type=int)
    parser.add_argument("--level", type=int)
    parser.add_argument("--stage", type=int)
    parser.add_argument("--reset", action="store_true", help="Xóa ứng viên đã quét")
    parser.add_argument("--offsets", default=probe.DEFAULT_OFFSETS)
    parser.add_argument("--pid", type=int, default=None, help="Ghi đè PID (để test)")
    parser.add_argument("--float-fields", default="", help="Các trường đọc theo float32, ví dụ 'hp,level' (mặc định int32)")
    args = parser.parse_args()

    if args.reset:
        probe.reset_candidates()
        return

    try:
        float_fields = probe.parse_float_fields(args.float_fields)
    except ValueError as e:
        print(f"[Offset Finder] {e}")
        raise SystemExit(2)

    pid = probe.resolve_pid(args.pid)
    if not pid:
        print("[Offset Finder] TFTClient-Win64-Shipping.exe chưa chạy.")
        raise SystemExit(1)
    create_time = probe.process_create_time(pid)
    handle = probe.open_process(pid)
    try:
        candidates = probe.load_session_candidates(pid, create_time)
        for field in ("gold", "hp", "level", "stage"):
            val = getattr(args, field)
            if val is not None:
                enc = probe.FLOAT32 if field in float_fields else probe.INT32
                left = probe.record_reading(handle, pid, create_time, args.offsets, candidates, field, val, enc)
                if left > probe.MAX_PERSIST_CANDIDATES:
                    print("[Offset Finder] Quá nhiều ứng viên để giữ qua nhiều lần chạy. Dùng --interactive để quét trong một phiên.")
    finally:
        probe.kernel32.CloseHandle(handle)


if __name__ == "__main__":
    try:
        main()
    except (PermissionError, probe.psutil.Error) as e:
        print(f"[Offset Finder] Lỗi: {e}")
        raise SystemExit(1)
