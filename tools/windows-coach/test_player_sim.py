import gc
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import tkinter as tk
import unittest

from PIL import Image

from operator_ui import Operator
from player_model import HOME, PlayerSession, Rejected, observe, snapshot, verify_replay
from player_table import SLOT_BOXES


def intent(session, kind, target=None, **override):
    return {"id": str(len(session.rows)), "actor": "player", "kind": kind,
            "target": {"board": HOME, **(target or {})}, "revision": session.state["revision"],
            "deadlineUs": 5000, **override}


def replay(session):
    data = json.loads(json.dumps(session.rows))
    return verify_replay(data)


class ModelTests(unittest.TestCase):
    def test_move_evidence_and_reproducible_replay(self):
        session = PlayerSession(lambda frame, _: frame)
        for i, board in enumerate(("amber", "violet", HOME), 1):
            self.assertEqual(session.perform(intent(session, "return" if board == HOME else "scout",
                                                    {"board": board}), i)["verdict"], "matched")
        result = session.perform(intent(session, "move", {"from": "P1", "slot": "P3"}), 4)
        self.assertEqual(result["verdict"], "matched")
        self.assertEqual(result["target"], {"board": HOME, "from": "P1", "slot": "P3"})
        before, after = (session.rows[result[key]]["state"] for key in ("before", "after"))
        self.assertEqual((before["view"], after["view"], after["visibleCells"]["P3"]), (HOME, HOME, "Jade-0"))
        self.assertNotIn("P1", after["visibleCells"])
        self.assertEqual(replay(session), snapshot(session.state))
        altered = json.loads(json.dumps(session.rows))
        altered[result["after"]]["state"]["visibleCells"]["P3"] = "Other"
        with self.assertRaisesRegex(Rejected, "frame_state_mismatch"):
            verify_replay(altered)

    def test_wrong_board_scout_drag_stale_duplicate_and_wrong_cell(self):
        session = PlayerSession(lambda frame, _: frame)
        fresh = intent(session, "move", {"from": "P1", "slot": "P2"})
        self.assertEqual(session.perform(intent(session, "move", {"board": "amber", "from": "P1", "slot": "P2"}), 0)
                         ["reason"], "wrong_board")
        session.perform(intent(session, "scout", {"board": "amber"}), 0)
        denied = session.perform(intent(session, "move", {"from": "P1", "slot": "P2"}), 0)
        self.assertEqual(denied["reason"], "scouting_read_only")
        session.perform(intent(session, "return"), 0)
        self.assertEqual(session.perform({**fresh, "id": "old-drag"}, 0)["reason"], "stale")
        self.assertEqual(session.perform(intent(session, "move", {"from": "P1", "slot": "P2"}, deadlineUs=0), 0)
                         ["reason"], "stale")
        wrong = intent(session, "move", {"from": "P1", "slot": "outside"})
        self.assertEqual(session.perform(wrong, 0)["reason"], "wrong_slot")
        self.assertEqual(session.perform(wrong, 0)["reason"], "duplicate")
        self.assertEqual([row["kind"] for row in session.rows if row["type"] == "dispatch"], ["scout", "return"])
        self.assertEqual(replay(session), snapshot(session.state))

    def test_observer_reports_wrong_slot_wrong_board_and_missing_evidence(self):
        session = PlayerSession(lambda frame, index: frame if index != 4 else None)
        before = snapshot(session.state)
        target = {"board": HOME, "from": "P1", "slot": "P3"}
        result = session.perform(intent(session, "move", target), 0)
        self.assertEqual((result["verdict"], result["reason"], result["after"]), ("unknown", "missing_frame", None))
        expected = snapshot(session.state)
        self.assertEqual(observe("move", target, before, {**expected, "view": "amber"}, expected),
                         ("different_action", "wrong_board"))
        misplaced = {**expected, "visibleCells": {"P2": "Jade-0"}}
        self.assertEqual(observe("move", target, before, misplaced, expected), ("different_action", "wrong_slot"))
        self.assertEqual(replay(session), expected)

    def test_economy_bench_swap_equipment_choice_and_match_end(self):
        session = PlayerSession(lambda frame, _: frame)

        def run(kind, target=None):
            self.assertEqual(session.perform(intent(session, kind, target), 0)["verdict"], "matched")

        run("buy", {"slot": 1})
        self.assertEqual((session.state["gold"], session.state["cells"]["B2"]), (10, "Jade-1"))
        run("move", {"from": "B2", "slot": "P5"})
        self.assertEqual((session.state["cells"]["B2"], session.state["cells"]["P5"]), ("Mica-0", "Jade-1"))
        run("equip", {"slot": "P5"})
        self.assertEqual(session.state["equipped"], {"Jade-1": "Lens"})
        run("sell", {"slot": "B2"})
        run("roll")
        self.assertEqual((session.state["rolls"], session.state["offers"][0]), (1, "Aster"))
        run("xp")
        self.assertEqual((session.state["gold"], session.state["xp"]), (5, 4))
        run("wait")
        self.assertEqual(session.state["phase"], "combat")
        self.assertEqual(session.perform(intent(session, "sell", {"slot": "B1"}), 0)["reason"], "planning_required")
        run("wait")
        self.assertEqual((session.state["round"], session.state["phase"]), (2, "choice"))
        run("choice", {"choice": "gear"})
        self.assertEqual((session.state["gear"], session.state["phase"]), (1, "planning"))
        for _ in range(4):
            run("wait")
        self.assertEqual(session.state["phase"], "ended")
        self.assertEqual(replay(session), snapshot(session.state))

    def test_finish_action_ends_the_session(self):
        session = PlayerSession(lambda frame, _: frame)
        self.assertEqual(session.perform(intent(session, "finish"), 0)["verdict"], "matched")
        self.assertEqual(session.perform(intent(session, "return"), 0)["reason"], "match_ended")

    @unittest.skipUnless(os.environ.get("TFT_UI_TEST_SCORER"), "optional pinned scorer path")
    def test_pinned_scorer_does_not_accept_tabletop_move(self):
        root = Path(os.environ["TFT_UI_TEST_SCORER"])
        pin = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()
        self.assertEqual(pin, "add2b7e9f309be255c6e2ee3725e038f0c889aa4")
        fixture = root / "src/data/fixtures/set19-simulator-replay/actions.jsonl"
        rows = [json.loads(line) for line in fixture.read_text(encoding="utf-8").splitlines() if line.strip()]
        suggestion = next(row for row in rows if row["type"] == "suggestion")
        suggestion["action"] = {"kind": "move", "from": "P1", "slot": "P3"}
        with tempfile.TemporaryDirectory() as tmp:
            probe = Path(tmp) / "move.jsonl"
            probe.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
            completed = subprocess.run(["node", str(root / "scripts/score-set19-simulator.js"), "--log", str(probe)],
                                       capture_output=True, encoding="utf-8", timeout=15)
        self.assertEqual(completed.returncode, 1)
        self.assertIn("expected buy with unitId and slot 1–5, roll, or xp", completed.stderr)


class TableGuiTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk display required: {error}")
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.opened = []
        self.operator = Operator(self.root, Path(temp.name), opener=self.opened.append)
        self.operator.mode.set("Mô phỏng thao tác người chơi")
        self.operator.sync_mode()
        self.operator.start_button.invoke()
        self.root.update()

    def tearDown(self):
        if hasattr(self, "operator"):
            self.operator.close()
            del self.operator, self.root
            gc.collect()

    def pointer(self, event, slot):
        left, top, right, bottom = SLOT_BOXES[slot]
        self.operator.table.board.event_generate(event, x=(left + right) // 2, y=(top + bottom) // 2)
        self.root.update()

    def drag(self, source, destination):
        self.pointer("<ButtonPress-1>", source)
        self.pointer("<B1-Motion>", destination)
        self.pointer("<ButtonRelease-1>", destination)

    def test_scout_buttons_mouse_drop_and_evidence(self):
        table = self.operator.table
        for board in ("amber", "violet"):
            table.scout_buttons[board].invoke()
            self.assertEqual(table.session.state["view"], board)
        self.drag("P3", "P4")
        self.assertEqual(table.session.rows[-1]["reason"], "scouting_read_only")
        table.scout_buttons[HOME].invoke()
        self.drag("P1", "P3")
        observation = table.session.rows[-1]
        self.assertEqual(observation["verdict"], "matched")
        self.assertEqual(table.session.state["cells"]["P3"], "Jade-0")
        folder = self.operator.last_evidence
        self.operator.stop_button.invoke()
        self.operator.open_button.invoke()
        self.assertEqual(self.opened, [folder])
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual((manifest["source"], manifest["live"], manifest["replay"], manifest["dispatches"]),
                         ("synthetic", "NOT_RUN", "verified", 4))
        self.assertEqual(manifest["finalState"]["visibleCells"]["P3"], "Jade-0")
        def pixels(frame_index):
            with Image.open(folder / "frames" / f"{frame_index:04d}.png") as frame:
                return [frame.getpixel((SLOT_BOXES[slot][0] + 80, SLOT_BOXES[slot][1] + 52))
                        for slot in ("P1", "P3")]
        before = pixels(observation["before"])
        after = pixels(observation["after"])
        self.assertNotEqual(before[0], before[1])
        self.assertEqual(after, before[::-1])
        for path, digest in manifest["frames"].items():
            self.assertEqual(hashlib.sha256((folder / path).read_bytes()).hexdigest(), digest)

    def test_buttons_update_economy_bench_and_phase(self):
        table = self.operator.table
        table.buy_buttons[0].invoke()
        self.assertEqual(table.session.state["cells"]["B2"], "Jade-1")
        self.drag("B2", "P5")
        table.equip_button.invoke()
        self.assertIn("Jade-1", table.session.state["equipped"])
        table.roll_button.invoke()
        table.xp_button.invoke()
        self.pointer("<ButtonPress-1>", "B2")
        self.pointer("<ButtonRelease-1>", "B2")
        table.sell_button.invoke()
        self.assertNotIn("B2", table.session.state["cells"])
        table.wait_button.invoke()
        table.wait_button.invoke()
        table.choice_buttons[0].invoke()
        self.assertEqual(table.session.state["phase"], "planning")
        folder = self.operator.last_evidence
        table.finish_button.invoke()
        self.assertIsNone(self.operator.table)
        self.assertEqual(json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
                         ["finalState"]["phase"], "ended")
