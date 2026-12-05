import gc
import os
from pathlib import Path
import re
import shutil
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


class BuyGuiSimulation(PinnedSimulation):
    """Capture a safe failure summary only for the synthetic BUY GUI test."""

    safe_messages = {
        "BUY_GUI_NODE_FAILURE_PROBE", "renderer did not start", "renderer exited before ack",
        "ack timed out", "renderer failed", "producer source must be clean",
        "stale_suggestion", "stale_capture", "capture_clock_adjusted", "ack_identity_or_clock_mismatch",
        "invalid_provenance", "invalid_frame_identity", "Unexpected end of JSON input",
    }
    system_codes = re.compile(r"code: '(EACCES|EBUSY|EEXIST|EINVAL|EIO|ENOENT|ENOSPC|EPERM|EPIPE|ETIMEDOUT)',?")
    error_line = re.compile(
        r"((?:Assertion|Type|Syntax|Reference|Range|System|CalledProcess|Timeout|FileNotFound)?Error)"
        r"(?: \[(ERR_[A-Z_]{2,48})\])?: (.*)"
    )
    fixture_frame = re.compile(
        r"(produce_external_fixture\.mjs|produce-set19-buy-smoke\.js|show-set19-suggestions\.js|"
        r"prove_external_buy\.py):([0-9]{1,6})(?::([0-9]{1,6}))?\)?$"
    )

    def __init__(self, *args):
        super().__init__(*args)
        self.diagnostic_stage = "preflight"
        self.diagnostic_process = None
        self.diagnostic_log = None

    def launch(self, args, log, stdin=b""):
        if Path(args[0]).stem == "node":
            self.diagnostic_stage = "producer_fixture"
        elif len(args) > 2 and Path(args[2]).name == "prove_external_buy.py":
            self.diagnostic_stage = "scorer_proof"
        self.diagnostic_log = log
        self.diagnostic_process = None
        self.diagnostic_process = super().launch(args, log, stdin=stdin)
        return self.diagnostic_process

    def diagnostics(self):
        process = self.diagnostic_process
        code = process.poll() if process is not None else None
        summary = [f"synthetic BUY stage={self.diagnostic_stage} exit={code if code is not None else 'unavailable'}"]
        if self.diagnostic_log is None:
            return summary[0]
        try:
            with self.diagnostic_log.open("rb") as stream:
                size = stream.seek(0, os.SEEK_END)
                stream.seek(max(0, size - 16_384))
                lines = stream.read(16_384).decode("utf-8", errors="replace").splitlines()
        except OSError:
            return summary[0] + "\noperator.log unavailable"
        # Only emit fixed messages and structured fields. Raw log text may contain machine paths or secrets.
        selected = []
        for line in lines:
            error = self.error_line.fullmatch(line)
            frame = self.fixture_frame.search(line) if line.lstrip().startswith("at ") else None
            if error:
                kind, error_code, message = error.groups()
                label = f"{kind} [{error_code}]" if error_code else kind
                selected.append(f"{label}: {message if message in self.safe_messages else '[details omitted]'}")
            elif frame:
                selected.append("at " + ":".join(part for part in frame.groups() if part))
            elif system_code := self.system_codes.fullmatch(line.strip()):
                selected.append(f"system code: {system_code[1]}")
            elif re.fullmatch(r"Node\.js v[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}", line):
                selected.append(line)
        return "\n".join(summary + (list(dict.fromkeys(selected))[-20:] or ["No allowlisted diagnostic lines"]))


class FailingBuyGuiSimulation(BuyGuiSimulation):
    def components(self, log, fetch):
        return {"runner": self.store, "producer": self.store}

    def prerequisites(self, log, live=False):
        pass

    def launch(self, args, log, stdin=b""):
        code = r"""
console.error("TypeError: profile=C:\\private\\fixture-profile.json token=probe-secret clip=/private/client.mkv");
console.error("  code: 'ENOENT',");
const error = new Error("BUY_GUI_NODE_FAILURE_PROBE");
error.stack += "\n    at probe (C:\\private\\produce_external_fixture.mjs:42:3)";
throw error;
"""
        return super().launch(["node", "-e", code], log, stdin=stdin)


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

    def until(self, predicate, timeout=10, diagnostics=None):
        stop = time.monotonic() + timeout
        while time.monotonic() < stop:
            self.root.update()
            if predicate():
                return
            time.sleep(0.02)
        self.fail(f"GUI wait timed out\n{diagnostics()}" if diagnostics else self.app.status.get())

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

    def run_buy_gui(self, operation_type):
        self.app.operation = operation_type
        self.app.start_button.invoke()
        operation = self.app.active
        self.assertIsNotNone(operation, "synthetic BUY operation did not start")
        seen = []
        self.until(lambda: (seen.append(self.app.card_title.get()) or self.app.active is None),
                   timeout=30, diagnostics=operation.diagnostics)
        path = self.app.last_evidence
        try:
            summary = json_file(path / "operator-manifest.json") if path else {}
        except (OSError, ValueError):
            self.fail(f"Invalid synthetic operator manifest\n{operation.diagnostics()}")
        diagnostics = operation.diagnostics()
        self.assertIsNotNone(path, diagnostics)
        self.assertEqual(tuple(summary.get(key) for key in ("status", "verdict", "live")),
                         ("passed", "not_dispatched", "NOT_RUN"), diagnostics)
        self.assertTrue(any(title.startswith("BUY") for title in seen), diagnostics)
        self.app.open_button.invoke()
        self.assertTrue(self.opened == [path], f"Synthetic evidence folder was not opened\n{diagnostics}")
        self.assertTrue((path / "proof" / "dry-run" / "game.mkv").is_file())
        self.assertTrue((path / "proof" / "manifest.json").is_file())
        self.assertTrue((path / "proof" / "dry-run.scorer.jsonl").is_file())

    @unittest.skipUnless(all(os.environ.get(f"TFT_UI_TEST_{p}") for p in ("RUNNER", "PRODUCER", "SCORER")),
                         "optional pinned integration paths")
    def test_simulation_button_runs_pinned_pipeline_and_opens_evidence(self):
        self.run_buy_gui(BuyGuiSimulation)

    @unittest.skipUnless(shutil.which("node"), "Node is required for the synthetic failure probe")
    def test_buy_gui_reports_filtered_node_failure(self):
        with self.assertRaises(AssertionError) as failed:
            self.run_buy_gui(FailingBuyGuiSimulation)
        message = str(failed.exception)
        self.assertIn("('failed', None, 'NOT_RUN')", message)
        self.assertIn("stage=producer_fixture exit=1", message)
        self.assertIn("Error: BUY_GUI_NODE_FAILURE_PROBE", message)
        self.assertIn("at produce_external_fixture.mjs:42:3", message)
        self.assertRegex(message, r"Node\.js v\d+\.\d+\.\d+$")
        self.assertIn("TypeError: [details omitted]", message)
        self.assertIn("system code: ENOENT", message)
        for private in ("private", "probe-secret", "fixture-profile.json", "client.mkv"):
            self.assertNotIn(private, message)
        log = (self.app.last_evidence / "operator.log").read_text(encoding="utf-8")
        self.assertRegex(log.rstrip().splitlines()[-1], r"^Node\.js v\d+\.\d+\.\d+$")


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
