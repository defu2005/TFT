"""Synthetic tabletop UI. The displayed image is the one saved as evidence."""
import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageDraw, ImageTk

from player_model import (BENCH, BOARD, CHOICE_OPTIONS, DEFAULT_SEED, HOME, LEGACY_SCENARIO, MATCH_SCENARIO,
                          MATCH_SCENARIOS, OPENING_SCENARIO,
                          SEATS, PlayerSession, save_evidence, snapshot)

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
    "bench_full": "Dãy dự bị đã đầy.",
    "board_full": "Bàn đã đủ quân theo cấp hiện tại.",
    "level_cap": "Đã đạt cấp tối đa của kịch bản.",
    "sold_out": "Ô cửa hàng đã trống.",
    "no_loot": "Không có loot chưa nhặt.",
    "no_item": "Kho không còn vật phẩm dùng.",
    "reroll_limit": "Đã dùng lượt đổi augment.",
    "seat_eliminated": "Ghế này đã bị loại trong kịch bản.",
    "results_required": "Chỉ kết thúc sau khi có bảng kết quả.",
    "loading": "Bàn thử đang tải. Dùng nút Đồng hồ fixture để đi tiếp.",
    "pve_locked": "Đang chạy PvE fixture. Chờ nhận thưởng để thao tác.",
    "stale_offer": "Offer đã đổi. Chọn lại trong shop hiện tại.",
}
PHASE_NAMES = {"loading": "Đang tải", "pve": "PvE fixture", "planning": "Chuẩn bị",
               "combat": "Combat fixture", "choice": "Lựa chọn", "results": "Kết quả", "ended": "Kết thúc"}
OPTION_NAMES = {"coin": "3 vàng", "gear": "Lens", "tonic": "Tonic", "trade": "Đổi 1 vàng lấy Lens",
                "skip": "Bỏ qua"}
CATEGORY_NAMES = {"augment": "Augment", "armory": "Kho lựa chọn", "carousel": "Carousel",
                  "patch_event": "Sự kiện fixture", "reward": "Phần thưởng"}


def draw_frame(state, scenario=MATCH_SCENARIO):
    image = Image.new("RGB", (WIDTH, HEIGHT), "#111821")
    draw = ImageDraw.Draw(image)
    view = state["view"]
    legacy = scenario == LEGACY_SCENARIO
    seat = SEATS[view]
    accent = seat.color
    draw.line((39, 28, 505, 28), fill=accent, width=3)
    title = "OWN TABLE" if view == HOME else view.upper()
    # tabletop-1 recorded the seat name without a number and drew the round footer in scout views.
    if legacy and view != HOME:
        title += " TABLE"
    if not legacy:
        title = f"SEAT {seat.number:02} / {title}"
    draw.text((39, 39), title, fill=accent, font_size=17)
    if view == HOME:
        own = f"{state['gold']} COINS  /  LEVEL {state['level']}  /  XP {state['xp']}  /  GEAR {state['gear']}"
        if "items" in state:
            own += f"  /  ITEMS {state['items']}  /  LOOT {state['loot']}"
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
            detail = state.get("camera") == "detail"
            stars = state.get("stars", {}).get(unit, 1)
            label = unit if stars == 1 else f"{unit} *{stars}"
            draw.text((left + 42, top + 30), label, fill="#eef5fc", font_size=16 if detail else 13)
            if unit in state["visibleEquipped"]:
                draw.ellipse((left+126, top+8, left+138, top+20), fill="#f7bf6a")
        if state.get("ping") == name:
            draw.rectangle((left + 2, top + 2, box[2] - 2, box[3] - 2), outline="#f7bf6a", width=2)
    detail_slot = state.get("inspect")
    if detail_slot:
        unit = state["visibleCells"].get(detail_slot) or "EMPTY"
        draw.text((39, 293), f"INSPECT {detail_slot} / {unit} / {state['visibleEquipped'].get(unit, '-')}",
                  fill=accent, font_size=12)
    if view == HOME:
        draw.text((39, 310), "RESERVE", fill="#dce5f1", font_size=13)
    if view == HOME or legacy:
        draw.text((39, 410), f"ROUND {state['round']}  /  {state['phase'].upper()}  /  REV {state['revision']}",
                  fill=accent, font_size=12)
    if state.get("scoreboard"):
        draw.rounded_rectangle((79, 88, 465, 388), radius=12, fill="#182433", outline=accent)
        draw.text((102, 105), "RESULTS" if state["phase"] in ("results", "ended") else "FIXTURE SCOREBOARD",
                  fill=accent, font_size=18)
        eliminated = {key: index for index, key in enumerate(state["eliminated"])}
        order = sorted(SEATS, key=lambda key: (-state["health"][key], -eliminated.get(key, -1), SEATS[key].number))
        for index, key in enumerate(order):
            hp = state["health"][key]
            draw.text((102, 141 + index * 27), f"{index + 1}.  SEAT {SEATS[key].number:02}   {key.upper():<8}   "
                      f"{hp} HP" + ("  OUT" if not hp else ""), fill="#eef5fc", font_size=13)
    return image


def slot_at(x, y):
    return next((name for name, (left, top, right, bottom) in SLOT_BOXES.items()
                 if left <= x < right and top <= y < bottom), None)


class PlayerTable:
    def __init__(self, parent, directory, finish, scenario=OPENING_SCENARIO, seed=DEFAULT_SEED):
        self.directory = directory
        self.finish = finish
        self.window = tk.Toplevel(parent)
        self.window.title("TFT Coach · Bàn thử người chơi")
        self.window.protocol("WM_DELETE_WINDOW", self.stop)
        self.session = PlayerSession(self.evidence_frame, scenario, seed)
        self.intent_number = 0
        self.selected = None
        self.drag = None
        self.pending_inspect = None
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
        if scenario in MATCH_SCENARIOS:
            view_controls = ttk.Frame(content)
            view_controls.pack(fill="x", pady=(0, 6))
            self.view_buttons = {}
            for label, kind, fields in (
                ("Camera tổng quan", "camera", lambda: {"mode": "overview"}),
                ("Camera chi tiết", "camera", lambda: {"mode": "detail"}),
                ("Đọc ô", "inspect", lambda: {"slot": self.selected}),
                ("Ping ô", "ping", lambda: {"slot": self.selected}),
                ("Bảng điểm", "scoreboard", lambda: {}),
            ):
                button = ttk.Button(view_controls, text=label, command=lambda k=kind, f=fields: self.act(k, f()))
                button.pack(side="left")
                self.view_buttons[label] = button

        body = ttk.Frame(content)
        body.pack(fill="both")
        self.board = tk.Canvas(body, width=WIDTH, height=HEIGHT, highlightthickness=0)
        self.board.pack(side="left")
        self.board.bind("<ButtonPress-1>", self.press)
        self.board.bind("<B1-Motion>", self.motion)
        self.board.bind("<ButtonRelease-1>", self.release)
        if scenario in MATCH_SCENARIOS:
            self.board.bind("<ButtonPress-3>", self.begin_inspect)
            self.board.bind("<ButtonRelease-3>", self.finish_inspect)
        self.window.bind("<Escape>", self.cancel_drag)

        sidebar = self.sidebar = ttk.Frame(body, padding=(13, 0, 0, 0))
        sidebar.pack(side="right", fill="y")
        tabs = ttk.Notebook(sidebar)
        tabs.pack(fill="both", expand=True)
        shop, inventory, turns = (ttk.Frame(tabs, padding=6) for _ in range(3))
        for tab, label in ((shop, "Shop"), (inventory, "Kho"), (turns, "Lượt")):
            tabs.add(tab, text=label)
        self.buy_buttons = [self.button(shop, "", lambda n=i: self.act("buy", {"slot": n}))
                            for i in range(1, 4)]
        self.roll_button = self.button(shop, "Đổi cửa hàng · 2 vàng", lambda: self.act("roll"))
        self.xp_button = self.button(shop, "Mua XP · 4 vàng", lambda: self.act("xp"))
        ttk.Label(inventory, textvariable=self.selection, wraplength=175).pack(anchor="w", pady=(10, 0))
        self.sell_button = self.button(inventory, "Bán quân đã chọn", lambda: self.act("sell", {"slot": self.selected}))
        self.equip_button = self.button(inventory, "Gắn Lens cho quân", lambda: self.act("equip", {"slot": self.selected}))
        self.choice_title = ttk.Label(turns)
        self.choice_title.pack(anchor="w")
        self.choice_buttons = [self.button(turns, "", lambda i=index: self.choose(i)) for index in range(2)]
        if scenario == OPENING_SCENARIO:
            self.clock_button = self.button(content, "Đồng hồ fixture", self.advance_clock)
        else:
            self.wait_button = self.button(turns, "Chờ / chuyển pha", lambda: self.act("wait"))
        self.finish_button = self.button(turns, "Kết thúc trận", lambda: self.act("finish"))
        if scenario in MATCH_SCENARIOS:
            self.lock_button = self.button(shop, "Khóa shop", lambda: self.act("lock"))
            self.unequip_button = self.button(inventory, "Tháo Lens", lambda: self.act("unequip", {"slot": self.selected}))
            self.pickup_button = self.button(inventory, "Nhặt loot", lambda: self.act("pickup"))
            self.item_button = self.button(inventory, "Dùng Tonic · +2 vàng", lambda: self.act("use_item"))
            self.reroll_button = self.button(turns, "Đổi augment", lambda: self.act("augment_reroll"))
        ttk.Label(content, textvariable=self.note, wraplength=720).pack(fill="x", pady=(9, 4))
        ttk.Button(content, text="Dừng và lưu bằng chứng", command=self.stop).pack(anchor="w")
        self.render(snapshot(self.session.state, scenario))
        self.window.update_idletasks()
        self.window.minsize(self.window.winfo_reqwidth(), self.window.winfo_reqheight())

    @staticmethod
    def button(parent, text, command):
        button = ttk.Button(parent, text=text, command=command)
        button.pack(fill="x", pady=2)
        return button

    def render(self, state):
        image = draw_frame(state, self.session.scenario)
        self.image = ImageTk.PhotoImage(image, master=self.window)
        self.board.delete("all")
        self.board.create_image(0, 0, anchor="nw", image=self.image)
        view = state["view"]
        seat = SEATS[view]
        self.viewed.set(f"Đang xem ghế {seat.number:02} · {seat.label}")
        self.scout_buttons[HOME].configure(state="disabled" if view == HOME else "normal")
        if self.session.scenario == OPENING_SCENARIO:
            ticks = self.session.state["phaseTicks"]
            label = "Đồng hồ fixture"
            if view == HOME:
                label += f" · {PHASE_NAMES[state['phase']]} · {ticks} tick · seed {state['seed']}"
            self.clock_button.configure(text=label, state="normal" if ticks else "disabled")
        if view == HOME:
            if not self.sidebar.winfo_manager():
                self.sidebar.pack(side="right", fill="y")
            for index, (button, name) in enumerate(zip(self.buy_buttons, state["offers"]), 1):
                button.configure(text=f"Mua {index} · {name or 'Trống'}")
                if self.session.scenario == OPENING_SCENARIO:
                    offer_id = state["offerIds"][index - 1]
                    revision = state["offerRevision"]
                    button.configure(command=lambda n=index, ref=offer_id, rev=revision: self.act(
                        "buy", {"slot": n, "offerId": ref, "offerRevision": rev}))
            active_choice = state["phase"] == "choice"
            category, options = self.choices(state)
            self.choice_title.configure(text=CATEGORY_NAMES[category] if active_choice else "Chưa đến lượt chọn")
            for button, option in zip(self.choice_buttons, options):
                button.configure(text=OPTION_NAMES.get(option, option), state="normal" if active_choice else "disabled")
            if self.session.scenario in MATCH_SCENARIOS:
                self.lock_button.configure(text="Mở khóa shop" if state["shopLocked"] else "Khóa shop")
                self.reroll_button.configure(state="normal" if active_choice and category == "augment" else "disabled")
                self.finish_button.configure(state="normal" if state["phase"] == "results" else "disabled")
        else:
            for button in self.buy_buttons:
                button.configure(text="")
            self.sidebar.pack_forget()
        return image

    @staticmethod
    def choices(state):
        pending = state.get("choices") or ()
        category = pending[0] if pending else "reward"
        return category, state["augmentOffer"] if category == "augment" else CHOICE_OPTIONS[category]

    def choose(self, index):
        category, options = self.choices(self.session.state)
        choice = options[index]
        if self.session.scenario not in MATCH_SCENARIOS and choice == "tonic":
            choice = "gear"
        self.act("choice", {"category": category, "choice": choice})

    def advance_clock(self):
        event = self.session.tick()
        # Capture normally updates the UI. Rerender on a missing frame so the current phase stays usable.
        if event["type"] == "rejected" or event["after"] is None:
            self.render(snapshot(self.session.state, self.session.scenario))
        self.note.set(REASONS.get(event["reason"], event["reason"]))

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
        if self.session.state.get("scoreboard"):
            return
        slot = slot_at(event.x, event.y)
        state = self.session.state
        self.selected = slot
        self.selection.set(f"Ô được chọn: {slot}" if slot else "Chọn một quân bằng chuột.")
        self.drag = ((event.x, event.y), slot, state["view"], state["revision"],
                     self.session.now() + 5_000_000) if slot else None

    def begin_inspect(self, event):
        state = self.session.state
        slot = slot_at(event.x, event.y)
        self.pending_inspect = None
        if slot and not state["scoreboard"]:
            self.pending_inspect = (slot, state["view"], state["revision"], self.session.now() + 5_000_000,
                                    [event.x, event.y])

    def finish_inspect(self, event):
        pending, self.pending_inspect = self.pending_inspect, None
        if pending is None:
            return
        slot, board, revision, deadline, down = pending
        if slot == slot_at(event.x, event.y):
            self.act("inspect", {"board": board, "slot": slot, "down": down, "up": [event.x, event.y]},
                     revision, deadline)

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

    def cancel_drag(self, _event=None):
        self.pending_inspect = None
        if self.drag:
            _, source, board, revision, deadline = self.drag
            self.drag = None
            self.board.delete("drag")
            self.act("cancel_drag", {"board": board, "from": source}, revision, deadline)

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
