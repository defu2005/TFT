import gc
import os
from pathlib import Path
import tempfile
import time
import tkinter as tk
import unittest

from operator_session import Operation, SessionError, Window, approved_profile, json_file, sha256, suggest, write_json
from operator_ui import MODES, Operator
from processes import python_console

WINDOW = Window(17, 25, "TFT fixture", (10, 20), (320, 180), 100)


class WaitingOperation(Operation):
    def components(self, log, fetch):
        return {}

    def prerequisites(self, log, live=False):
        pass

    def simulation(self, parts, directory, log):
        marker = directory / "child-finished"
        code = (
            "import pathlib,subprocess,sys,time;"
            "subprocess.Popen([sys.executable,'-c',"
            "'import pathlib,sys,time; time.sleep(1.5); pathlib.Path(sys.argv[1]).touch()',sys.argv[1]]);"
            "pathlib.Path(sys.argv[2]).touch();time.sleep(60)"
        )
        process = self.launch([python_console(), "-c", code, marker, directory / "child-started"], log)
        self.wait(process, log)


class PinnedSimulation(Operation):
    def components(self, log, fetch):
        return {key: Path(os.environ[f"TFT_UI_TEST_{key.upper()}"]) for key in ("runner", "producer", "scorer")}


class FakeReadOnly(PinnedSimulation):
    def prerequisites(self, log, live=False):
        super().prerequisites(log, live=False)

    def read_only(self, parts, directory, log, configs):
        producer, runner = configs
        assert producer["window"] == WINDOW.identity() and runner["hwnd"] == WINDOW.hwnd
        (directory / "fake-read-only-started").touch()
        return "not_dispatched"


class GuiTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk display required: {error}")
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Path(temp.name)
        self.visible = [WINDOW]
        self.opened = []
        self.profile = None
        visible = self.visible
        self.app = Operator(self.root, self.store, inventory=lambda: list(visible), operation=WaitingOperation,
                            opener=self.opened.append, chooser=lambda: self.profile)

    def tearDown(self):
        if hasattr(self, "app"):
            if self.app.active:
                self.app.stop()
                self.until(lambda: self.app.active is None)
            self.app.close()
            del self.app, self.root
            gc.collect()

    def until(self, predicate, timeout=10):
        stop = time.monotonic() + timeout
        while time.monotonic() < stop:
            self.root.update()
            if predicate():
                return
            time.sleep(0.02)
        self.fail(self.app.status.get())

    def profile_fixture(self):
        one = self.store / "hud.json"
        two = self.store / "context.json"
        box = [0, 0, 1, 1]
        hud = dict.fromkeys(("hp", "stage_round", "xp", "reroll_price"), box)
        hud["bench_empty"] = {"slot": 4, "box": box, "signature": bytes(range(64)).hex()}
        write_json(one, hud)
        anchor = {"box": box, "signatures": [bytes(range(64)).hex()],
                  "max_error": 15, "min_correlation": .95}
        groups = ("capacity", "arena", "controls", "scouting", "combat", "transition", "occluded")
        write_json(two, {"aspect_ratio": [16, 9], **dict.fromkeys(groups, [anchor])})
        path = self.store / "profile.json"
        write_json(path, {
            "profileApproval": {"reference": "fixture only",
                "layout": {"backend": "screen", "patch": "19.1", "clientOriginPx": [10, 20],
                           "clientSizePx": [320, 180], "dpiScalePercent": 100, "uiScalePercent": 100},
                "hud": {"path": one.name, "sha256": sha256(one)},
                "context": {"path": two.name, "sha256": sha256(two)}},
            "decision": {"patch": "19.1", "purchaseMode": "visible_bench", "priorities": {"ekko": 5}},
            "slotCentersPx": [[10, 10]] * 5,
        })
        return path

    def live_selection(self):
        self.app.mode.set(tuple(MODES)[1])
        self.app.sync_mode()

    def test_missing_profile_and_changed_window_reach_ui(self):
        self.live_selection()
        self.assertEqual(self.app.selected_window(), WINDOW)
        self.app.start_button.invoke()
        self.until(lambda: self.app.active is None)
        self.assertIn("Chọn hồ sơ", self.app.status.get())
        self.profile = self.profile_fixture()
        self.app.profile_button.invoke()
        self.app.confirmed.set(True)
        self.visible.clear()
        self.app.check_button.invoke()
        self.until(lambda: self.app.active is None)
        self.assertIn("Cửa sổ TFT đã đổi", self.app.status.get())
        self.assertFalse((self.store / "sessions").exists())

    def test_approved_profile_hash_and_geometry(self):
        path = self.profile_fixture()
        producer, runner = approved_profile(path, WINDOW, 2, True, lambda: self.visible)
        self.assertEqual(producer["window"], WINDOW.identity())
        self.assertEqual(runner["slot"], 2)
        self.assertEqual(runner["clientSize"], [320, 180])
        self.assertTrue(Path(producer["profileApproval"]["hud"]["path"]).samefile(self.store / "hud.json"))
        (self.store / "hud.json").write_text('{"changed":true}', encoding="utf-8")
        with self.assertRaisesRegex(SessionError, "SHA-256"):
            approved_profile(path, WINDOW, 2, True, lambda: self.visible)

    def test_stop_cleans_child_tree_and_opens_partial_evidence(self):
        self.app.start_button.invoke()
        self.until(lambda: self.app.last_evidence and (self.app.last_evidence / "child-started").exists())
        path = self.app.last_evidence
        self.app.open_button.invoke()
        self.assertEqual(self.opened, [path])
        self.app.stop_button.invoke()
        self.until(lambda: self.app.active is None)
        self.assertEqual(json_file(path / "operator-manifest.json")["status"], "stopped")
        time.sleep(1.7)
        self.assertFalse((path / "child-finished").exists())

    @unittest.skipUnless(all(os.environ.get(f"TFT_UI_TEST_{p}") for p in ("RUNNER", "PRODUCER", "SCORER")),
                         "optional pinned integration paths")
    def test_read_only_buttons_validate_pinned_profile_content_before_start(self):
        self.app.operation = FakeReadOnly
        self.live_selection()
        for kind, content in (("hud", "{}"), ("context", "{}"), ("context", "{broken"),
                              ("hud", "{broken"), ("context", '{"aspect_ratio":[16,9]}')):
            with self.subTest(kind=kind, content=content):
                self.profile = self.profile_fixture()
                config = json_file(self.profile)
                entry = config["profileApproval"][kind]
                target = self.store / entry["path"]
                target.write_text(content, encoding="utf-8")
                entry["sha256"] = sha256(target)
                write_json(self.profile, config)
                self.app.profile_button.invoke()
                self.app.confirmed.set(True)
                for button in (self.app.check_button, self.app.start_button):
                    button.invoke()
                    self.until(lambda: self.app.active is None)
                    label = "HUD" if kind == "hud" else "Context"
                    self.assertIn(f"Profile {label} lỗi", self.app.status.get())
                    self.assertIn("Chọn lại hồ sơ", self.app.status.get())
                    self.assertFalse((self.store / "sessions").exists())
        self.profile = self.profile_fixture()
        config = json_file(self.profile)
        del config["profileApproval"]["hud"]["sha256"]
        write_json(self.profile, config)
        self.app.profile_button.invoke()
        self.app.confirmed.set(True)
        self.app.check_button.invoke()
        self.until(lambda: self.app.active is None)
        self.assertIn("Profile HUD lỗi", self.app.status.get())

        self.profile = self.profile_fixture()
        self.app.profile_button.invoke()
        self.app.confirmed.set(True)
        self.app.check_button.invoke()
        self.until(lambda: self.app.active is None)
        self.assertIn("sẵn sàng", self.app.status.get())
        self.app.start_button.invoke()
        self.until(lambda: self.app.active is None)
        self.assertTrue((self.app.last_evidence / "fake-read-only-started").is_file(), self.app.status.get())

    @unittest.skipUnless(all(os.environ.get(f"TFT_UI_TEST_{p}") for p in ("RUNNER", "PRODUCER", "SCORER")),
                         "optional pinned integration paths")
    def test_simulation_button_runs_pinned_pipeline_and_opens_evidence(self):
        self.app.operation = PinnedSimulation
        self.app.start_button.invoke()
        seen = []
        self.until(lambda: (seen.append(self.app.card_title.get()) or self.app.active is None), timeout=30)
        path = self.app.last_evidence
        summary = json_file(path / "operator-manifest.json")
        self.assertEqual((summary["status"], summary["verdict"], summary["live"]),
                         ("passed", "not_dispatched", "NOT_RUN"), self.app.status.get())
        self.assertTrue(any(title.startswith("BUY") for title in seen))
        self.app.open_button.invoke()
        self.assertEqual(self.opened, [path])
        self.assertTrue((path / "proof" / "dry-run" / "game.mkv").is_file())
        self.assertTrue((path / "proof" / "manifest.json").is_file())
        self.assertTrue((path / "proof" / "dry-run.scorer.jsonl").is_file())


class CardTests(unittest.TestCase):
    def test_read_only_card_expires_and_invalidate_clears(self):
        card = {"type": "suggestion", "source": "screen", "action": "buy",
                "at": {"frame": 8}, "stateRevision": 1, "emittedAtMs": 100,
                "emittedAtMediaMs": 1, "validUntilMediaMs": 51}
        self.assertEqual(suggest([card], 149, False), card)
        self.assertIsNone(suggest([card], 150, False))
        self.assertIsNone(suggest([card, {"type": "invalidate", "suggestionFrame": 8, "stateRevision": 1}], 101, False))


if __name__ == "__main__":
    unittest.main()
