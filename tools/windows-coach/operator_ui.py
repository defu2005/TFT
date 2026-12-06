"""Tk operator for the pinned TFT Coach proof and read-only runner."""
import ctypes
import hashlib
import os
from pathlib import Path
from queue import Empty, Queue
import subprocess
import sys
import tempfile
from threading import Thread
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from operator_session import Operation, SessionError, json_file, windows, write_json


MODES = {"Mô phỏng": "simulation", "Theo dõi Windows · chỉ đọc": "read_only",
         "Mô phỏng thao tác người chơi": "tabletop"}
BG = "#111827"
PANEL = "#1b2535"
TEXT = "#e8effb"
MUTED = "#a9bbd2"
ACCENT = "#68dcc6"


def open_folder(path):
    if os.name == "nt":
        os.startfile(path)
    else:
        subprocess.Popen(["xdg-open", str(path)], start_new_session=True)


class Operator:
    def __init__(self, root, store, *, inventory=windows, operation=Operation, opener=open_folder, chooser=None):
        self.root, self.store = root, store
        self.inventory, self.operation, self.opener = inventory, operation, opener
        self.chooser = chooser or (lambda: filedialog.askopenfilename(
            parent=root, title="Chọn hồ sơ BUY đã duyệt", filetypes=[("Hồ sơ JSON", "*.json")]))
        self.messages = Queue()
        self.active = None
        self.table = None
        self.worker = None
        self.closing = False
        self.window_rows = []
        self.last_evidence = None
        self.profile = None
        self.mode = tk.StringVar(master=root, value=next(iter(MODES)))
        self.profile_name = tk.StringVar(master=root, value="Chưa chọn hồ sơ")
        self.status = tk.StringVar(master=root, value="Chuẩn bị pipeline để bắt đầu.")
        self.card_title = tk.StringVar(master=root, value="Chưa có thẻ")
        self.card_detail = tk.StringVar(master=root)
        self.confirmed = tk.BooleanVar(master=root)
        self.slot = tk.StringVar(master=root, value="1")

        root.title("TFT Coach")
        root.geometry("780x570")
        root.minsize(680, 520)
        root.configure(bg=BG)
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure("TFrame", background=BG)
        style.configure("TLabel", background=BG, foreground=TEXT, font=("Segoe UI", 11))
        style.configure("TButton", padding=(12, 7), font=("Segoe UI", 10))
        style.configure("Primary.TButton", background=ACCENT, foreground=BG)
        style.map("Primary.TButton", background=[("active", "#99e8d9"), ("disabled", "#a0adb7")])
        style.configure("TCheckbutton", background=BG, foreground=TEXT, font=("Segoe UI", 10))
        style.map("TCheckbutton", background=[("active", BG)])
        style.configure("TCombobox", padding=5, font=("Segoe UI", 10))

        main = ttk.Frame(root, padding=(28, 22))
        main.pack(fill="both", expand=True)
        main.columnconfigure(1, weight=1)
        tk.Label(main, text="TFT Coach", bg=BG, fg=TEXT, font=("Segoe UI", 25, "bold")).grid(
            row=0, column=0, columnspan=3, sticky="w")
        tk.Label(main, text="Set 19  •  Phiên BUY", bg=BG, fg=ACCENT, font=("Segoe UI", 10)).grid(
            row=1, column=0, columnspan=3, sticky="w", pady=(0, 18))

        ttk.Label(main, text="Chế độ").grid(row=2, column=0, sticky="w", padx=(0, 15))
        self.mode_box = ttk.Combobox(main, state="readonly", textvariable=self.mode, values=list(MODES))
        self.mode_box.grid(row=2, column=1, columnspan=2, sticky="ew")
        self.mode_box.bind("<<ComboboxSelected>>", self.sync_mode)

        ttk.Label(main, text="Cửa sổ TFT").grid(row=3, column=0, sticky="w", pady=7)
        self.window_box = ttk.Combobox(main, state="readonly")
        self.window_box.grid(row=3, column=1, sticky="ew")
        self.refresh_button = ttk.Button(main, text="Tải lại", command=self.refresh_windows)
        self.refresh_button.grid(row=3, column=2, sticky="ew", padx=(9, 0))

        ttk.Label(main, text="Hồ sơ").grid(row=4, column=0, sticky="w", pady=6)
        self.profile_label = ttk.Label(main, textvariable=self.profile_name, wraplength=360)
        self.profile_label.grid(row=4, column=1, sticky="w")
        self.profile_button = ttk.Button(main, text="Chọn hồ sơ…", command=self.choose_profile)
        self.profile_button.grid(row=4, column=2, sticky="ew", padx=(9, 0))

        ttk.Label(main, text="Ô BUY").grid(row=5, column=0, sticky="w", pady=7)
        selection = ttk.Frame(main)
        selection.grid(row=5, column=1, columnspan=2, sticky="w")
        self.slot_box = ttk.Combobox(selection, state="readonly", width=3, textvariable=self.slot, values=(1, 2, 3, 4, 5))
        self.slot_box.pack(side="left", padx=(0, 8))
        self.confirm_box = ttk.Checkbutton(selection, text="Đã xác nhận phiên luyện tập và layout", variable=self.confirmed)
        self.confirm_box.pack(side="left")

        card = tk.Frame(main, bg=PANEL, padx=19, pady=13, highlightbackground="#32445c", highlightthickness=1)
        card.grid(row=6, column=0, columnspan=3, sticky="nsew", pady=(15, 12))
        main.rowconfigure(6, weight=1)
        tk.Label(card, textvariable=self.card_title, bg=PANEL, fg=TEXT, font=("Segoe UI", 17, "bold"),
                 anchor="w").pack(fill="x")
        tk.Label(card, textvariable=self.card_detail, bg=PANEL, fg=MUTED, font=("Segoe UI", 10),
                 anchor="w", justify="left", wraplength=610).pack(fill="x", pady=(4, 0))

        ttk.Label(main, textvariable=self.status, wraplength=680).grid(
            row=7, column=0, columnspan=3, sticky="w", pady=(0, 10))
        actions = ttk.Frame(main)
        actions.grid(row=8, column=0, columnspan=3, sticky="ew")
        self.prepare_button = ttk.Button(actions, text="Chuẩn bị pipeline", command=lambda: self.start("prepare"))
        self.check_button = ttk.Button(actions, text="Kiểm tra", command=lambda: self.start("check"))
        self.start_button = ttk.Button(actions, text="Bắt đầu", style="Primary.TButton", command=lambda: self.start("start"))
        self.stop_button = ttk.Button(actions, text="Dừng", command=self.stop)
        self.open_button = ttk.Button(actions, text="Mở bằng chứng", command=self.open_evidence)
        for button in (self.prepare_button, self.check_button, self.start_button, self.stop_button, self.open_button):
            button.pack(side="left", padx=(0, 7))
        tk.Label(main, text="Live NOT_RUN", bg=BG, fg=MUTED, font=("Segoe UI", 9)).grid(
            row=9, column=0, columnspan=3, sticky="w", pady=(10, 0))
        self.tools_button = ttk.Button(main, text="Thư mục công cụ…", command=self.choose_tools)
        self.tools_button.grid(row=9, column=1, columnspan=2, sticky="e", pady=(10, 0))
        self.audit_button = ttk.Button(main, text="Kiểm ảnh bằng chứng…", command=self.audit_tabletop)
        self.audit_button.grid(row=9, column=1, sticky="w", pady=(10, 0))
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.sync_mode()
        self.timer = root.after(40, self.poll)

    def sync_mode(self, _=None):
        mode = MODES[self.mode.get()]
        busy = self.active or self.table
        live = mode == "read_only" and not busy
        for control in (self.window_box, self.slot_box):
            control.configure(state="readonly" if live else "disabled")
        for control in (self.profile_button, self.refresh_button, self.confirm_box):
            control.configure(state="normal" if live else "disabled")
        for control in (self.prepare_button, self.check_button):
            control.configure(state="disabled" if busy or mode == "tabletop" else "normal")
        self.start_button.configure(state="disabled" if busy else "normal")
        self.mode_box.configure(state="disabled" if busy else "readonly")
        self.tools_button.configure(state="disabled" if busy else "normal")
        self.audit_button.configure(state="disabled" if busy else "normal")
        self.stop_button.configure(state="normal" if busy else "disabled")
        self.open_button.configure(state="normal" if self.last_evidence else "disabled")
        if live and not self.window_rows:
            self.refresh_windows()

    def refresh_windows(self):
        try:
            selected = self.selected_window()
            self.window_rows = self.inventory()
            self.window_box.configure(values=[
                f"{item.title.strip()} · PID {item.pid} · HWND {item.hwnd} · {item.size[0]}×{item.size[1]}"
                for item in self.window_rows])
            self.window_box.set("")
            if selected in self.window_rows:
                self.window_box.current(self.window_rows.index(selected))
            elif self.window_rows:
                self.window_box.current(0)
            else:
                self.status.set("Chưa có cửa sổ TFT hiển thị.")
        except (OSError, SessionError) as error:
            self.window_rows = []
            self.window_box.configure(values=[])
            self.window_box.set("")
            self.status.set(str(error))

    def selected_window(self):
        index = self.window_box.current()
        return self.window_rows[index] if 0 <= index < len(self.window_rows) else None

    def choose_profile(self):
        result = self.chooser()
        if result:
            self.profile = Path(result)
            self.profile_name.set(self.profile.name)
            self.confirmed.set(False)

    def choose_tools(self):
        folder = filedialog.askdirectory(parent=self.root, title="Chọn thư mục chứa công cụ đã cài")
        if not folder:
            return
        try:
            self.store.mkdir(parents=True, exist_ok=True)
            path = self.store / "tool-folders.json"
            saved = json_file(path) if path.exists() else []
            write_json(path, [folder, *(item for item in saved if item != folder)])
            self.status.set("Đã lưu thư mục công cụ. Chọn Kiểm tra để xác minh.")
        except (OSError, ValueError, TypeError) as error:
            self.status.set(f"Không lưu được cấu hình công cụ · {error}")

    def start(self, task):
        if self.active or self.table:
            return
        if MODES[self.mode.get()] == "tabletop":
            if task == "start":
                self.start_tabletop()
            return
        snapshot = dict(mode=MODES[self.mode.get()], profile=self.profile, window=self.selected_window(),
                        slot=int(self.slot.get()), confirmed=self.confirmed.get())
        messages = self.messages
        self.active = self.operation(self.store, lambda key, value: messages.put((key, value)), self.inventory)
        self.status.set("Đang kiểm tra điều kiện…")
        if task == "start":
            self.last_evidence = None
            self.show_card(None)
        self.sync_mode()
        self.worker = Thread(target=self.active.perform, args=(task,), kwargs=snapshot, daemon=False)
        self.worker.start()

    def start_tabletop(self):
        try:
            from player_model import create_evidence
            from player_table import PlayerTable

            directory = create_evidence(self.store)
            self.table = PlayerTable(self.root, directory, self.finish_tabletop)
        except (ImportError, OSError, tk.TclError) as error:
            self.status.set(f"Không mở được bàn thử · {error}")
            return
        self.last_evidence = directory
        self.card_title.set("Bàn thử synthetic")
        self.card_detail.set("Thao tác trong cửa sổ bàn thử. Live NOT_RUN.")
        self.status.set("Đang chạy bàn thử người chơi.")
        self.sync_mode()

    def finish_tabletop(self, message):
        self.table = None
        self.status.set(message)
        self.sync_mode()

    def show_card(self, card):
        if card:
            self.card_title.set(f"BUY {card['unitId']} · Ô {card['slot']}")
            provenance = "Mô phỏng" if card["source"] == "replay" else "Chỉ đọc"
            self.card_detail.set(f"{provenance}  •  {card['goldCost']} vàng  •  Frame {card['at']['frame']}  •  Revision {card['stateRevision']}")
        else:
            self.card_title.set("Không có thẻ đang hiệu lực")
            self.card_detail.set("")

    def poll(self):
        try:
            while True:
                key, value = self.messages.get_nowait()
                if key == "status":
                    self.status.set(value)
                elif key == "card":
                    self.show_card(value)
                elif key == "evidence":
                    self.last_evidence = value
                    self.open_button.configure(state="normal")
                elif key == "finished":
                    state, message = value
                    self.worker.join()
                    self.worker = None
                    self.active = None
                    self.status.set(message if state != "failed" else f"Không thể hoàn tất · {message}")
                    if state != "passed" or MODES[self.mode.get()] == "read_only":
                        self.show_card(None)
                    if self.closing:
                        self.root.destroy()
                        return
                    self.sync_mode()
        except Empty:
            pass
        self.timer = self.root.after(40, self.poll)

    def stop(self):
        if self.table:
            self.table.stop()
        elif self.active:
            self.status.set("Đang dừng và dọn tiến trình…")
            self.active.stop()

    def close(self):
        if self.table:
            self.table.stop()
        if self.active:
            self.closing = True
            self.stop()
        else:
            self.root.after_cancel(self.timer)
            self.root.destroy()

    def open_evidence(self):
        if self.last_evidence and self.last_evidence.is_dir():
            try:
                self.opener(self.last_evidence)
            except OSError as error:
                self.status.set(f"Không mở được thư mục bằng chứng · {error}")

    def audit_tabletop(self):
        from player_model import audit_evidence

        selected = filedialog.askdirectory(parent=self.root, title="Chọn thư mục bằng chứng bàn thử",
                                           initialdir=str(self.last_evidence or self.store))
        if not selected:
            return
        path = Path(selected)
        try:
            result = audit_evidence(path)
            write_json(path / "audit.json", result)
            self.last_evidence = path
            self.open_button.configure(state="normal")
            unknown = sum(row["verdict"] == "unknown" for row in result["results"])
            errors = len(result["integrityErrors"])
            replay = ("Replay xác định" if result["replay"] == "verified" else "Tham chiếu replay sai")
            self.status.set(f"{replay} · {unknown} thao tác unknown · {errors} lỗi toàn vẹn · xem audit.json")
        except (OSError, ValueError, KeyError, TypeError, IndexError) as error:
            self.status.set(f"Không xác minh được bundle · {error}")


ERROR_ALREADY_EXISTS = 183


class SingleInstanceLock:
    """OS-backed single-instance mutex scoped by the resolved TFT Coach store path."""

    def __init__(self, store: Path):
        resolved = Path(store).resolve()
        self.store = resolved
        key = hashlib.sha256(str(resolved).lower().encode("utf-8")).hexdigest()[:16]
        self.mutex_name = f"Local\\TFTCoach_SingleInstance_{key}"
        self.lock_path = Path(tempfile.gettempdir()) / f"tft-coach-instance-{key}.lock"
        self.acquired = False
        self._handle = None
        self._fd: int | None = None

    def acquire(self) -> bool:
        if os.name == "nt":
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
            kernel32.CreateMutexW.restype = ctypes.c_void_p
            kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
            kernel32.CloseHandle.restype = ctypes.c_bool
            handle = kernel32.CreateMutexW(None, False, self.mutex_name)
            err = ctypes.get_last_error()
            if not handle:
                raise OSError(err, f"CreateMutexW failed for {self.mutex_name}")
            if err == ERROR_ALREADY_EXISTS:
                kernel32.CloseHandle(handle)
                self.acquired = False
                return False
            self._handle = handle
            self.acquired = True
            return True

        import fcntl

        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.lock_path, os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(fd)
            self.acquired = False
            return False
        except Exception:
            os.close(fd)
            raise
        self._fd = fd
        self.acquired = True
        return True

    def release(self) -> None:
        if self._handle is not None:
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
            kernel32.CloseHandle.restype = ctypes.c_bool
            kernel32.CloseHandle(self._handle)
            self._handle = None
        if self._fd is not None:
            import fcntl

            try:
                fcntl.flock(self._fd, fcntl.LOCK_UN)
            finally:
                os.close(self._fd)
                self._fd = None
        self.acquired = False

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.release()


def default_store_path() -> Path:
    override = os.environ.get("TFT_COACH_STORE")
    if override:
        return Path(override)
    return Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share") / "TFTCoach"


def main(store=None, on_duplicate=None):
    target_store = Path(store) if store is not None else default_store_path()
    with SingleInstanceLock(target_store) as lock:
        if not lock.acquired:
            if on_duplicate is not None:
                on_duplicate(target_store)
            elif os.name == "nt":
                ctypes.windll.user32.MessageBoxW(
                    None,
                    "TFT Coach đang chạy ở một cửa sổ khác.",
                    "TFT Coach",
                    0x40,
                )
            else:
                print(f"TFT Coach đã có tiến trình đang chạy cho {target_store}.", file=sys.stderr)
            return 1

        root = tk.Tk()
        try:
            Operator(root, target_store)
            root.mainloop()
        except (OSError, tk.TclError) as error:
            messagebox.showerror("TFT Coach", str(error), parent=root)
            return 1
        return 0
