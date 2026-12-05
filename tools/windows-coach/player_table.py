"""Synthetic tabletop UI. The displayed image is the one saved as evidence."""
import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageDraw, ImageTk

from player_model import BENCH, BOARD, HOME, SEATS, PlayerSession, save_evidence, snapshot

WIDTH, HEIGHT = 544, 432
SLOT_BOXES = {
    name: (x, y, x + 150, y + 59)
    for names, ys in ((BOARD, (91, 158, 225)), (BENCH, (336,)))
    for names_row, y in zip((names[i:i + 3] for i in range(0, len(names), 3)), ys)
    for name, x in zip(names_row, (39, 197, 355))
}
REASONS = {
    "state_confirmed": "Đã xác nhận từ khung trạng thái sau thao tác.",
    "wrong_board": "Thao tác sai bàn.",
    "already_viewing": "Đang xem bàn này.",
    "scouting_read_only": "Đang scout. Về bàn mình để thao tác.",
    "planning_required": "Chỉ thao tác trong pha chuẩn bị.",
    "wrong_slot": "Ô đích không hợp lệ.",
    "empty_source": "Chọn ô đang có quân.",
    "duplicate": "Thao tác trùng đã bị chặn.",
    "stale": "Thao tác hết hạn hoặc trạng thái đã đổi.",
    "purchase_unavailable": "Thiếu vàng, hết chỗ bench hoặc ô mua trống.",
    "gear_unavailable": "Không còn trang bị phù hợp.",
    "insufficient_gold": "Không đủ vàng.",
    "choice_unavailable": "Chưa đến lượt lựa chọn.",
    "choice_required": "Chọn phần thưởng trước khi đi tiếp.",
    "match_ended": "Kịch bản đã kết thúc.",
    "missing_frame": "Thiếu khung bằng chứng.",
}


def draw_frame(state):
    image = Image.new("RGB", (WIDTH, HEIGHT), "#111821")
    draw = ImageDraw.Draw(image)
    view = state["view"]
    seat = SEATS[view]
    accent = seat.color
    draw.line((39, 28, 505, 28), fill=accent, width=3)
    title = "OWN TABLE" if view == HOME else view.upper()
    draw.text((39, 39), f"SEAT {seat.number:02} / {title}", fill=accent, font_size=17)
    if view == HOME:
        own = f"{state['gold']} COINS  /  LEVEL {state['level']}  /  XP {state['xp']}  /  GEAR {state['gear']}"
    else:
        own = "SCOUT VIEW  /  READ ONLY"
    draw.text((39, 67), own, fill="#c0ccdc", font_size=12)
    for name, box in SLOT_BOXES.items():
        if name in BENCH and view != HOME:
            continue
        left, top, _, _ = box
        unit = state["visibleCells"].get(name)
        draw.rounded_rectangle(box, radius=9, fill="#243b46" if unit else "#1a2532",
                               outline=accent if unit else "#3c4a61")
        draw.text((left + 9, top + 7), name, fill="#c0ccdc", font_size=11)
        if unit:
            draw.polygon([(left+24, top+28), (left+34, top+38), (left+24, top+48), (left+14, top+38)], fill=accent)
            draw.text((left + 42, top + 30), unit, fill="#eef5fc", font_size=13)
            if unit in state["visibleEquipped"]:
                draw.ellipse((left+126, top+8, left+138, top+20), fill="#f7bf6a")
    if view == HOME:
        draw.text((39, 310), "RESERVE", fill="#dce5f1", font_size=13)
        draw.text((39, 410), f"ROUND {state['round']}  /  {state['phase'].upper()}  /  REV {state['revision']}",
                  fill=accent, font_size=12)
    return image


def slot_at(x, y):
    return next((name for name, (left, top, right, bottom) in SLOT_BOXES.items()
                 if left <= x < right and top <= y < bottom), None)


class PlayerTable:
    def __init__(self, parent, directory, finish):
        self.directory = directory
        self.finish = finish
        self.window = tk.Toplevel(parent)
        self.window.title("TFT Coach · Bàn thử người chơi")
        self.window.protocol("WM_DELETE_WINDOW", self.stop)
        self.session = PlayerSession(self.evidence_frame)
        self.intent_number = 0
        self.selected = None
        self.drag = None
        self.closed = False
        self.note = tk.StringVar(master=self.window, value="Chọn ghế 02–08 để scout, hoặc về ghế 01 để thao tác.")
        self.viewed = tk.StringVar(master=self.window)
        self.selection = tk.StringVar(master=self.window, value="Chọn một quân bằng chuột.")
        content = ttk.Frame(self.window, padding=15)
        content.pack(fill="both", expand=True)
        ttk.Label(content, text="Bàn thử người chơi", font=("Segoe UI", 18, "bold")).pack(anchor="w")
        view_toolbar = ttk.Frame(content)
        view_toolbar.pack(fill="x", pady=(8, 7))
        self.scout_buttons = {}
        for index, (board, seat) in enumerate(SEATS.items()):
            row, column = divmod(index, 4)
            view_toolbar.columnconfigure(column, weight=1, uniform="seat")
            button = ttk.Button(view_toolbar, text=f"{seat.number:02} · {seat.label}",
                                command=lambda b=board: self.act("return" if b == HOME else "scout", {"board": b}))
            button.grid(row=row, column=column, sticky="ew", padx=2, pady=2)
            self.scout_buttons[board] = button
        ttk.Label(content, textvariable=self.viewed).pack(anchor="w", pady=(0, 6))

        body = ttk.Frame(content)
        body.pack(fill="both")
        self.board = tk.Canvas(body, width=WIDTH, height=HEIGHT, highlightthickness=0)
        self.board.pack(side="left")
        self.board.bind("<ButtonPress-1>", self.press)
        self.board.bind("<B1-Motion>", self.motion)
        self.board.bind("<ButtonRelease-1>", self.release)

        sidebar = self.sidebar = ttk.Frame(body, padding=(13, 0, 0, 0))
        sidebar.pack(side="right", fill="y")
        ttk.Label(sidebar, text="Giao dịch").pack(anchor="w")
        self.buy_buttons = [self.button(sidebar, "", lambda n=i: self.act("buy", {"slot": n}))
                            for i in range(1, 4)]
        self.roll_button = self.button(sidebar, "Đổi cửa hàng · 2 vàng", lambda: self.act("roll"))
        self.xp_button = self.button(sidebar, "Mua XP · 4 vàng", lambda: self.act("xp"))
        ttk.Label(sidebar, textvariable=self.selection, wraplength=175).pack(anchor="w", pady=(10, 0))
        self.sell_button = self.button(sidebar, "Bán quân đã chọn", lambda: self.act("sell", {"slot": self.selected}))
        self.equip_button = self.button(sidebar, "Gắn Lens cho quân", lambda: self.act("equip", {"slot": self.selected}))
        ttk.Label(sidebar, text="Lượt chơi").pack(anchor="w", pady=(10, 0))
        self.choice_buttons = [self.button(sidebar, label, lambda c=key: self.act("choice", {"choice": c}))
                               for key, label in (("coin", "Chọn 3 vàng"), ("gear", "Chọn trang bị"))]
        self.wait_button = self.button(sidebar, "Chờ / chuyển pha", lambda: self.act("wait"))
        self.finish_button = self.button(sidebar, "Kết thúc trận", lambda: self.act("finish"))
        ttk.Label(content, textvariable=self.note, wraplength=720).pack(fill="x", pady=(9, 4))
        ttk.Button(content, text="Dừng và lưu bằng chứng", command=self.stop).pack(anchor="w")
        self.render(snapshot(self.session.state))
        self.window.update_idletasks()
        self.window.minsize(self.window.winfo_reqwidth(), self.window.winfo_reqheight())

    @staticmethod
    def button(parent, text, command):
        button = ttk.Button(parent, text=text, command=command)
        button.pack(fill="x", pady=2)
        return button

    def render(self, state):
        image = draw_frame(state)
        self.image = ImageTk.PhotoImage(image, master=self.window)
        self.board.delete("all")
        self.board.create_image(0, 0, anchor="nw", image=self.image)
        view = state["view"]
        seat = SEATS[view]
        self.viewed.set(f"Đang xem ghế {seat.number:02} · {seat.label}")
        self.scout_buttons[HOME].configure(state="disabled" if view == HOME else "normal")
        if view == HOME:
            if not self.sidebar.winfo_manager():
                self.sidebar.pack(side="right", fill="y")
            for index, (button, name) in enumerate(zip(self.buy_buttons, state["offers"]), 1):
                button.configure(text=f"Mua {index} · {name or 'Trống'}")
            for button in self.choice_buttons:
                button.configure(state="normal" if state["phase"] == "choice" else "disabled")
        else:
            for button in self.buy_buttons:
                button.configure(text="")
            self.sidebar.pack_forget()
        return image

    def evidence_frame(self, state, index):
        image = self.render(state)
        try:
            image.save(self.directory / "frames" / f"{index:04d}.png")
        except OSError:
            return None
        return state

    def act(self, kind, fields=None, revision=None, deadline=None):
        self.intent_number += 1
        state = self.session.state
        event = self.session.perform({
            "id": f"input-{self.intent_number}", "actor": "player", "kind": kind,
            "target": {"board": state["view"], **(fields or {})},
            "revision": state["revision"] if revision is None else revision,
            "deadlineUs": self.session.now() + 5_000_000 if deadline is None else deadline,
        })
        if event["type"] == "observed":
            if kind == "move":
                self.selected = event["target"]["slot"]
            elif kind in ("scout", "return", "sell"):
                self.selected = None
        self.selection.set(f"Ô được chọn: {self.selected}" if self.selected else "Chọn một quân bằng chuột.")
        self.note.set(REASONS.get(event["reason"], event["reason"]))
        if self.session.state["phase"] == "ended":
            self.stop("match_ended")

    def press(self, event):
        slot = slot_at(event.x, event.y)
        state = self.session.state
        self.selected = slot
        self.selection.set(f"Ô được chọn: {slot}" if slot else "Chọn một quân bằng chuột.")
        self.drag = ((event.x, event.y), slot, state["view"], state["revision"],
                     self.session.now() + 5_000_000) if slot else None

    def motion(self, event):
        if self.drag:
            self.board.delete("drag")
            self.board.create_line(*self.drag[0], event.x, event.y, fill="#f7bf6a", dash=(4, 3), tags="drag")

    def release(self, event):
        self.board.delete("drag")
        if not self.drag:
            return
        start, source, board, revision, deadline = self.drag
        self.drag = None
        if abs(start[0] - event.x) + abs(start[1] - event.y) > 8:
            self.act("move", {"board": board, "from": source, "slot": slot_at(event.x, event.y)}, revision, deadline)

    def stop(self, reason="operator_stop"):
        if self.closed:
            return
        self.closed = True
        self.session.close(reason)
        try:
            save_evidence(self.directory, self.session.rows)
            self.finish("Đã lưu timeline, frame và manifest của bàn thử.")
        except (OSError, ValueError) as error:
            self.finish(f"Không lưu được bằng chứng bàn thử · {error}")
        finally:
            self.window.destroy()
