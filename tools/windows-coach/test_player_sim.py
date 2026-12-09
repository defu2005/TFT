import gc
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from PIL import Image

from client_gesture import plan_gesture
from operator_ui import Operator
from player_model import (HOME, LEGACY_SCENARIO, MATCH_SCENARIO, OPENING_SCENARIO, SCENARIO, SEATS,
                          PlayerSession, Rejected, audit_evidence, observe, snapshot, verify_replay)
from player_table import SLOT_BOXES, PlayerTable


EXPECTED_BOARDS = {
    "amber": {"P2": "A-Quartz", "P6": "A-Spark"},
    "violet": {"P3": "V-Aster", "P7": "V-Flint"},
    "coral": {"P1": "C-Reef", "P9": "C-Pearl"},
    "jade": {"P1": "J-Fern", "P5": "J-Pine"},
    "indigo": {"P4": "I-Cloud", "P8": "I-Rain"},
    "rose": {"P5": "R-Bloom", "P9": "R-Thorn"},
    "slate": {"P2": "S-Pebble", "P7": "S-Spire"},
}
SCOUT_FIELDS = {"view", "revision", "visibleCells", "visibleEquipped"}


def intent(session, kind, target=None, **override):
    return {"id": str(len(session.rows)), "actor": "player", "kind": kind,
            "target": {"board": HOME, **(target or {})}, "revision": session.state["revision"],
            "deadlineUs": 5000, **override}


def replay(session):
    data = json.loads(json.dumps(session.rows))
    return verify_replay(data)


class ModelTests(unittest.TestCase):
    def test_opening_rejections_leave_economy_intact_and_replay(self):
        def run(seed):
            session = PlayerSession(lambda frame, _: frame, OPENING_SCENARIO, seed=seed)

            def rejected(action, reason, target=None, **override):
                state = snapshot(session.state, OPENING_SCENARIO)
                count = len(session.rows)
                result = session.perform(intent(session, action, target, **override), 0)
                self.assertEqual((result["verdict"], result["reason"]), ("not_dispatched", reason))
                self.assertEqual(snapshot(session.state, OPENING_SCENARIO), state)
                self.assertEqual([row["type"] for row in session.rows[count:]], ["intent", "rejected"])

            def buy(slot):
                return {"slot": slot, "offerId": session.state["offerIds"][slot - 1],
                        "offerRevision": session.state["offerRevision"]}

            rejected("roll", "loading")
            session.tick(0)
            rejected("roll", "pve_locked")
            session.tick(0)
            self.assertEqual((session.state["round"], session.state["gold"], session.state["loot"]), (1, 12, 1))
            opening = tuple(session.state["offers"])
            if seed == 19:
                rejected("move", "board_full", {"from": "B1", "slot": "P3"})
                rejected("buy", "stale", buy(1), deadlineUs=0)
                stale = buy(1)
                session.perform(intent(session, "roll"), 0)
                rejected("buy", "stale_offer", stale)
                rejected("buy", "wrong_board", {**buy(1), "board": "amber"})
                first = intent(session, "buy", buy(1))
                self.assertEqual(session.perform(first, 0)["verdict"], "matched")
                rejected("buy", "duplicate", buy(2), id=first["id"])
                self.assertEqual(session.perform(intent(session, "buy", buy(2)), 0)["verdict"], "matched")
                rejected("buy", "bench_full", buy(3))
                session.perform(intent(session, "xp"), 0)
                rejected("xp", "insufficient_gold")
                self.assertEqual(session.perform(intent(session, "roll"), 0)["verdict"], "matched")
                rejected("buy", "insufficient_gold", buy(1))
                rejected("roll", "insufficient_gold")
                session.tick(0)
                session.tick(0)
                rejected("roll", "planning_required")
            self.assertEqual(replay(session), snapshot(session.state, OPENING_SCENARIO))
            return opening, session.rows

        first = run(19)
        self.assertEqual(first, run(19))
        self.assertNotEqual(first[0], run(20)[0])

    def test_fixture_limits_reject_before_dispatch_and_replay(self):
        session = PlayerSession(lambda frame, _: frame, MATCH_SCENARIO)
        def run(action, target=None):
            return session.perform(intent(session, action, target), 0)
        self.assertEqual(run("move", {"from": "B1", "slot": "P3"})["reason"], "board_full")
        self.assertEqual(run("finish")["reason"], "results_required")
        self.assertEqual(run("pickup")["reason"], "no_loot")
        for slot in (1, 2):
            self.assertEqual(run("buy", {"slot": slot})["verdict"], "matched")
        self.assertEqual(run("buy", {"slot": 3})["reason"], "bench_full")
        for _ in range(2):
            self.assertEqual(run("xp")["verdict"], "matched")
        self.assertEqual(session.state["level"], 3)
        self.assertEqual(run("xp")["reason"], "insufficient_gold")
        self.assertEqual(run("move", {"from": "B1", "slot": "P3"})["verdict"], "matched")
        self.assertEqual(run("buy", {"slot": 1})["reason"], "sold_out")
        self.assertEqual(run("unequip", {"slot": "P3"})["reason"], "gear_unavailable")
        self.assertEqual(run("use_item")["verdict"], "matched")
        self.assertEqual(run("use_item")["reason"], "no_item")
        run("wait")
        run("wait")
        self.assertEqual(run("choice", {"category": "armory", "choice": "gear"})["reason"], "unknown_choice")
        self.assertEqual(run("augment_reroll")["verdict"], "matched")
        self.assertEqual(run("augment_reroll")["reason"], "reroll_limit")
        self.assertEqual(replay(session), snapshot(session.state, MATCH_SCENARIO))

    def test_all_seats_project_only_the_active_snapshot_and_leave_fixtures_intact(self):
        session = PlayerSession(lambda frame, _: frame)
        home = snapshot(session.state)
        self.assertEqual(tuple(SEATS), (HOME, *EXPECTED_BOARDS))
        self.assertEqual([seat.number for seat in SEATS.values()], list(range(1, 9)))
        for board in (*EXPECTED_BOARDS, "amber", "slate"):
            with self.subTest(board=board):
                attempt = session.perform(intent(session, "scout", {"board": board}), 0)
                self.assertEqual(attempt["verdict"], "matched")
                frame = session.rows[attempt["after"]]["state"]
                self.assertEqual(set(frame), SCOUT_FIELDS)
                self.assertEqual(frame["visibleCells"], EXPECTED_BOARDS[board])
                self.assertEqual(frame["visibleEquipped"], {})
                frame_copy = snapshot(session.state)
                frame_copy["visibleCells"].clear()
                self.assertEqual(dict(SEATS[board].units), EXPECTED_BOARDS[board])
                self.assertEqual({key: session.state[key] for key in ("cells", "gold", "offers", "equipped")},
                                 {key: home[key] for key in ("cells", "gold", "offers", "equipped")})
        self.assertEqual(replay(session), snapshot(session.state))

    def test_legacy_two_seat_timeline_remains_replayable(self):
        session = PlayerSession(lambda frame, _: frame, LEGACY_SCENARIO)
        session.perform(intent(session, "scout", {"board": "amber"}), 0)
        self.assertEqual(replay(session), snapshot(session.state, LEGACY_SCENARIO))
        self.assertEqual(session.perform(intent(session, "scout", {"board": "coral"}), 0)["reason"], "wrong_board")

    def test_audit_reads_legacy_bundles(self):
        fixture = Path(__file__).with_name("fixtures") / "tabletop-audit-history.zip"

        def evidence_bytes(folder):
            return {path.relative_to(folder).as_posix(): path.read_bytes()
                    for path in folder.rglob("*") if path.is_file()}

        with tempfile.TemporaryDirectory() as tmp, ZipFile(fixture) as archive:
            root = Path(tmp)
            archive.extractall(root)
            for scenario, count in ((LEGACY_SCENARIO, 13), (SCENARIO, 3)):
                with self.subTest(scenario=scenario):
                    folder = root / scenario
                    originals = {name.removeprefix(f"{scenario}/"): archive.read(name)
                                 for name in archive.namelist() if name.startswith(f"{scenario}/")}
                    manifest = json.loads(originals["manifest.json"])
                    self.assertEqual(len(manifest["frames"]), 2 * count)
                    intact = audit_evidence(folder)
                    self.assertEqual(intact["replay"], "verified")
                    self.assertEqual(intact["dispatches"], count)
                    self.assertEqual(intact["integrityErrors"], [])
                    self.assertEqual([row["verdict"] for row in intact["results"]], ["matched"] * count)
                    self.assertEqual(evidence_bytes(folder), originals)

                    rows = [json.loads(line) for line in originals["timeline.jsonl"].splitlines()]
                    move = next(row for row in rows if row["type"] == "observed" and row["kind"] == "move")
                    scout = next(row for row in rows if row["type"] == "observed" and row["kind"] == "scout")
                    after = f"frames/{move['after']:04d}.png"
                    for reason in ("missing_frame", "frame_state_mismatch", "frame_reference_mismatch",
                                   "frame_decode_failed"):
                        with self.subTest(reason=reason):
                            copied = root / f"{scenario}-{reason}"
                            shutil.copytree(folder, copied)
                            case_manifest = json.loads(originals["manifest.json"])
                            if reason == "missing_frame":
                                (copied / after).unlink()
                            elif reason == "frame_reference_mismatch":
                                altered = [dict(row) for row in rows]
                                altered[move["seq"]].update(before=move["after"], after=move["before"])
                                timeline = "".join(json.dumps(row) + "\n" for row in altered).encode("utf-8")
                                (copied / "timeline.jsonl").write_bytes(timeline)
                                case_manifest["timelineSha256"] = hashlib.sha256(timeline).hexdigest()
                            else:
                                image = (originals[f"frames/{scout['after']:04d}.png"]
                                         if reason == "frame_state_mismatch" else b"not a PNG")
                                (copied / after).write_bytes(image)
                                case_manifest["frames"][after] = hashlib.sha256(image).hexdigest()
                            (copied / "manifest.json").write_text(json.dumps(case_manifest), encoding="utf-8")
                            submitted = evidence_bytes(copied)
                            audit = audit_evidence(copied)
                            self.assertEqual(audit["dispatches"], count)
                            expected = [dict(result) for result in intact["results"]]
                            affected = next(row for row in expected if row["seq"] == move["seq"])
                            affected.update(verdict="unknown", reason=reason)
                            self.assertEqual(audit["results"], expected)
                            self.assertEqual(affected["recordedVerdict"], "matched")
                            self.assertEqual([error["reason"] for error in audit["integrityErrors"]], [reason])
                            self.assertEqual(evidence_bytes(copied), submitted)
                    self.assertEqual(evidence_bytes(folder), originals)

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
        for board in ("seat-09", HOME, None, []):
            self.assertEqual(session.perform(intent(session, "scout", {"board": board}), 0)["reason"], "wrong_board")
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
        with patch("player_table.PlayerTable", side_effect=lambda *args: PlayerTable(*args, scenario=MATCH_SCENARIO)):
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

    def test_planned_inspect_reaches_the_visible_slot(self):
        table = self.operator.table
        left, top, right, bottom = SLOT_BOXES["P5"]
        point = [(left + right) // 2, (top + bottom) // 2]
        gesture = plan_gesture({"size": [544, 432], "targets": {"hex:P5": point}}, "inspect-unit", "hex:P5")
        for item in gesture["events"]:
            kind = {"down": "ButtonPress", "up": "ButtonRelease"}[item["event"]]
            self.assertEqual(item["button"], "right")
            table.board.event_generate(f"<{kind}-3>", x=item["at"][0], y=item["at"][1])
            self.root.update()
        event = table.session.rows[-1]
        self.assertEqual(event["type"], "observed")
        self.assertEqual(event["target"], {"board": HOME, "slot": "P5", "down": point, "up": point})
        self.assertEqual(table.session.state["inspect"], "P5")
        self.pointer("<ButtonPress-3>", "B1")
        table.roll_button.invoke()
        self.pointer("<ButtonRelease-3>", "B1")
        self.assertEqual(table.session.rows[-1]["reason"], "stale")
        self.assertEqual(table.session.state["inspect"], "P5")

    def test_opening_clock_shop_lock_and_upgrade_across_rounds(self):
        self.operator.stop_button.invoke()
        self.operator.start_button.invoke()
        self.root.update()
        table = self.operator.table
        self.assertTrue(table.board.winfo_viewable())

        def state():
            return table.session.state

        self.assertIn("seed 19", table.clock_button.cget("text"))
        self.assertEqual(state()["phase"], "loading")
        table.buy_buttons[0].invoke()
        self.assertEqual(table.session.rows[-1]["reason"], "loading")
        table.clock_button.invoke()
        self.assertEqual(state()["phase"], "pve")
        table.clock_button.invoke()
        self.assertEqual((state()["phase"], state()["gold"], state()["loot"]), ("planning", 12, 1))
        table.pickup_button.invoke()
        self.assertEqual(state()["loot"], 0)
        table.buy_buttons[0].invoke()
        table.roll_button.invoke()
        table.roll_button.invoke()
        table.buy_buttons[1].invoke()
        self.assertEqual((state()["stars"]["Jade-0"], state()["gold"]), (2, 4))
        self.assertNotIn("B2", state()["cells"])
        self.drag("B1", "P1")
        self.assertEqual((state()["cells"]["B1"], state()["cells"]["P1"]), ("Jade-0", "Spark-0"))
        table.xp_button.invoke()
        self.assertEqual((state()["xp"], state()["gold"]), (4, 0))
        self.pointer("<ButtonPress-1>", "P1")
        self.pointer("<ButtonRelease-1>", "P1")
        table.sell_button.invoke()
        self.assertEqual((state()["gold"], "Spark-0" in state()["stars"]), (1, False))
        table.lock_button.invoke()
        offers = state()["offers"][:], state()["offerIds"][:], state()["offerRevision"]
        for _ in range(3):
            table.clock_button.invoke()
        self.assertEqual((state()["round"], state()["gold"]), (2, 4))
        self.assertEqual((state()["offers"], state()["offerIds"], state()["offerRevision"]), offers)
        self.assertTrue(table.clock_button.instate(("disabled",)))
        table.choice_buttons[0].invoke()
        table.choice_buttons[0].invoke()
        table.lock_button.invoke()
        before = state()["gold"]
        for _ in range(3):
            table.clock_button.invoke()
        self.assertEqual((state()["round"], state()["gold"], state()["offerRevision"]), (3, before + 3, offers[2] + 1))
        self.assertTrue(set(filter(None, offers[1])).isdisjoint(state()["offerIds"]))
        folder = table.directory
        self.operator.stop_button.invoke()
        audit = audit_evidence(folder)
        self.assertEqual(audit["integrityErrors"], [])
        self.assertEqual(audit["replay"], "verified")
        self.assertTrue(all(row["actor"] == "player" for row in table.session.rows if row["type"] == "dispatch"))
        self.assertTrue(all(row["actor"] == "fixture" for row in table.session.rows if row["type"] == "effect"))

    def test_scout_buttons_mouse_drop_and_evidence(self):
        table = self.operator.table
        own = snapshot(table.session.state)
        self.assertEqual(set(table.scout_buttons), {HOME, *EXPECTED_BOARDS})
        route = (*EXPECTED_BOARDS, "violet", "amber", "violet")
        for board in route:
            table.scout_buttons[board].invoke()
            self.assertEqual(table.session.state["view"], board)
            self.assertEqual(table.viewed.get(), f"Đang xem ghế {SEATS[board].number:02} · {SEATS[board].label}")
            self.assertEqual(table.sidebar.winfo_manager(), "")
            self.assertTrue(all(button.cget("text") == "" for button in table.buy_buttons))
            observation = table.session.rows[-1]
            self.assertEqual((observation["actor"], observation["target"], observation["verdict"]),
                             ("player", {"board": board}, "matched"))
            frame = table.session.rows[observation["after"]]
            self.assertEqual(frame["state"]["visibleCells"], EXPECTED_BOARDS[board])
            self.assertEqual(set(frame["state"]), SCOUT_FIELDS | {"camera", "inspect", "ping"})
            image_path = table.directory / "frames" / f"{frame['seq']:04d}.png"
            with Image.open(image_path) as image:
                occupied = {
                    slot for slot, (left, top, _, _) in SLOT_BOXES.items()
                    if slot.startswith("P") and image.getpixel((left + 80, top + 52)) == (36, 59, 70)
                }
            self.assertEqual(occupied, set(EXPECTED_BOARDS[board]))
        self.drag("P3", "P4")
        self.assertEqual(table.session.rows[-1]["reason"], "scouting_read_only")
        self.assertEqual(table.session.state["cells"], own["cells"])
        table.scout_buttons[HOME].invoke()
        self.assertIn("ghế 01", table.viewed.get())
        self.assertEqual(table.sidebar.winfo_manager(), "pack")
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
                         ("synthetic", "NOT_RUN", "verified", len(route) + 2))
        self.assertEqual(manifest["scenario"], MATCH_SCENARIO)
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
        intact = audit_evidence(folder)
        self.assertEqual(intact["results"][-1]["verdict"], "matched")
        for bad in ("missing_frame", "frame_hash_mismatch", "frame_reference_mismatch",
                    "frame_state_mismatch", "frame_decode_failed"):
            with self.subTest(bad=bad):
                copied = folder.parent / bad
                shutil.copytree(folder, copied)
                timeline = copied / "timeline.jsonl"
                manifest_path = copied / "manifest.json"
                copy_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                relative_image = f"frames/{observation['after']:04d}.png"
                image = copied / relative_image
                if bad == "missing_frame":
                    image.unlink()
                elif bad == "frame_hash_mismatch":
                    image.write_bytes(image.read_bytes() + b"changed")
                elif bad == "frame_reference_mismatch":
                    rows = [json.loads(line) for line in timeline.read_bytes().splitlines()]
                    row = rows[observation["seq"]]
                    row["before"], row["after"] = row["after"], row["before"]
                    timeline.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
                    copy_manifest["timelineSha256"] = hashlib.sha256(timeline.read_bytes()).hexdigest()
                else:
                    scout_frame = next(row["after"] for row in table.session.rows if row["type"] == "observed")
                    image.write_bytes((folder / "frames" / f"{scout_frame:04d}.png").read_bytes()
                                      if bad == "frame_state_mismatch" else b"not a PNG")
                    copy_manifest["frames"][relative_image] = hashlib.sha256(image.read_bytes()).hexdigest()
                manifest_path.write_text(json.dumps(copy_manifest), encoding="utf-8")
                submitted = timeline.read_bytes(), manifest_path.read_bytes()
                audit = audit_evidence(copied)
                self.assertEqual(audit["results"][:-1], intact["results"][:-1])
                self.assertEqual((audit["results"][-1]["verdict"], audit["results"][-1]["reason"]),
                                 ("unknown", bad))
                self.assertEqual(audit["dispatches"], manifest["dispatches"])
                self.assertEqual(audit["results"][-1]["recordedVerdict"], "matched")
                self.assertIn(bad, [error["reason"] for error in audit["integrityErrors"]])
                self.assertEqual(audit["replay"], "observation_reference_mismatch"
                                 if bad == "frame_reference_mismatch" else "verified")
                with patch("operator_ui.filedialog.askdirectory", return_value=str(copied)):
                    self.operator.audit_button.invoke()
                self.assertIn("1 thao tác unknown", self.operator.status.get())
                self.assertIn("lỗi toàn vẹn", self.operator.status.get())
                self.assertEqual(json.loads((copied / "audit.json").read_text(encoding="utf-8")), audit)
                self.assertEqual((timeline.read_bytes(), manifest_path.read_bytes()), submitted)

    def test_buttons_update_economy_bench_and_phase(self):
        table = self.operator.table
        table.buy_buttons[0].invoke()
        self.assertEqual(table.session.state["cells"]["B2"], "Jade-1")
        self.drag("B2", "P5")
        self.pointer("<ButtonPress-1>", "P5")
        table.cancel_drag()
        self.assertEqual(table.session.rows[-1]["kind"], "cancel_drag")
        self.assertEqual(table.session.state["cells"]["P5"], "Jade-1")
        table.equip_button.invoke()
        self.assertIn("Jade-1", table.session.state["equipped"])
        table.unequip_button.invoke()
        self.assertNotIn("Jade-1", table.session.state["equipped"])
        table.roll_button.invoke()
        table.xp_button.invoke()
        self.pointer("<ButtonPress-1>", "B2")
        self.pointer("<ButtonRelease-1>", "B2")
        table.sell_button.invoke()
        self.assertNotIn("B2", table.session.state["cells"])
        table.lock_button.invoke()
        offers = list(table.session.state["offers"])
        table.view_buttons["Camera chi tiết"].invoke()
        self.pointer("<ButtonPress-1>", "P5")
        self.pointer("<ButtonRelease-1>", "P5")
        table.view_buttons["Đọc ô"].invoke()
        table.view_buttons["Ping ô"].invoke()
        state = table.session.state
        self.assertEqual((state["camera"], state["inspect"], state["ping"]), ("detail", "P5", "P5"))
        table.view_buttons["Bảng điểm"].invoke()
        self.assertTrue(table.session.state["scoreboard"])
        table.view_buttons["Bảng điểm"].invoke()
        table.wait_button.invoke()
        table.wait_button.invoke()
        self.assertEqual(table.session.state["offers"], offers)
        table.reroll_button.invoke()
        table.choice_buttons[1].invoke()
        table.choice_buttons[0].invoke()
        self.assertEqual(table.session.state["phase"], "planning")
        table.pickup_button.invoke()
        gold = table.session.state["gold"]
        table.item_button.invoke()
        self.assertEqual(table.session.state["gold"], gold + 2)
        table.lock_button.invoke()
        table.wait_button.invoke()
        table.wait_button.invoke()
        self.assertNotEqual(table.session.state["offers"], offers)
        table.choice_buttons[0].invoke()
        table.choice_buttons[0].invoke()
        self.assertEqual(table.session.state["phase"], "planning")
        self.assertIn("amber", table.session.state["eliminated"])
        table.scout_buttons["amber"].invoke()
        self.assertEqual(table.session.rows[-1]["reason"], "seat_eliminated")
        table.wait_button.invoke()
        table.wait_button.invoke()
        table.choice_buttons[0].invoke()
        for _ in range(4):
            table.wait_button.invoke()
        self.assertEqual(table.session.state["phase"], "results")
        folder = self.operator.last_evidence
        table.finish_button.invoke()
        self.assertIsNone(self.operator.table)
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual((manifest["patch"], manifest["mode"], manifest["finalState"]["phase"]),
                         ("19.1", "standard-8-seat-fixture", "ended"))
        self.assertEqual([choice["category"] for choice in manifest["finalState"]["decisions"]],
                         ["augment", "armory", "carousel", "patch_event", "reward"])
        self.assertTrue(all(row["verdict"] == "matched" for row in audit_evidence(folder)["results"]
                            if row["reason"] != "seat_eliminated"))
