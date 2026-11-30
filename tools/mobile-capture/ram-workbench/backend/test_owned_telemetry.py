"""Exercise the real self-capture binary, archive, and observation replay on Linux."""

from datetime import datetime, timezone
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from mobile_pilot import Pilot
from owned_archive import write_snapshot
from owned_reader import decode_stream
from owned_telemetry import export_log, fixture_logs, replay


class OwnedTelemetryTests(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("TFT_TEST_TELEMETRY_PROBE"), "requires a native telemetry fixture build")
    def test_binary_to_archive_and_paired_observations(self):
        probe = os.environ["TFT_TEST_TELEMETRY_PROBE"]
        with TemporaryDirectory() as scratch:
            root = Path(scratch)
            session_id = "e" * 32
            logs = []
            for sequence in (1, 2, 31):
                identity = f"{sequence:032x}"
                run = subprocess.run([probe, "--stream-owned", identity, str(sequence), "1500"],
                                     capture_output=True, check=True)
                process, memory, regions, maps, reason, verified = decode_stream(
                    run.stdout, identity, sequence, "completed")
                self.assertTrue(verified)
                self.assertEqual(reason, "completed")
                self.assertEqual(process["telemetry_version"], 1)
                write_snapshot(root / f"{identity}.tftsnap", {
                    "id": identity, "session_id": session_id, "sequence": sequence, "process": process,
                    "started_at": datetime.now(timezone.utc).isoformat(),
                }, memory, regions, maps)
                logs.append(run.stderr.decode("ascii"))

            path = root / "fixture.log"
            path.write_text("ignored row\n" + "".join(logs), encoding="utf-8")
            rows, report = replay(root, path)
            self.assertEqual(report["paired"], 3)
            self.assertEqual(report["sequenceGaps"], 28)
            self.assertEqual(report["disagreements"], [])
            self.assertEqual(len(rows), 6)
            self.assertTrue(all(row["label"] == "synthetic" for row in rows))
            self.assertEqual(rows[0]["fields"]["gold"], {"status": "observed", "value": 0})
            self.assertEqual(rows[4]["fields"]["hp"], {"status": "observed", "value": 85})
            self.assertEqual(rows[4]["fields"]["stage"], {"status": "observed", "value": 3})
            self.assertEqual(rows[4]["fields"]["xp"], {"status": "observed", "value": {"current": 6, "needed": 8}})

            changed = logs[1].replace(" 2 1 100 ", " 2 5 100 ", 1)
            path.write_text(logs[0] + changed, encoding="utf-8")
            rows, report = replay(root, path)
            self.assertEqual(report["disagreements"], [{"sequence": 2, "fields": ["gold"]}])
            self.assertEqual(report["logObserved"], 2)
            self.assertEqual(report["fieldCoverage"]["gold"], {
                "ramObserved": 3, "logObserved": 2, "paired": 2, "disagreements": 1, "supported": True,
            })
            self.assertEqual(report["fieldCoverage"]["xp"], {
                "ramObserved": 3, "logObserved": 2, "paired": 2, "disagreements": 0, "supported": True,
            })
            self.assertEqual(report["fieldCoverage"]["shop"], {
                "ramObserved": 0, "logObserved": 0, "paired": 0, "disagreements": 0, "supported": False,
            })
            self.assertEqual(rows[-1]["fields"]["hp"], {"status": "unknown", "value": None})
            self.assertEqual(rows[-1]["fields"]["shop"], {"status": "unsupported", "value": None})

    def test_log_filters_other_sessions_and_rejects_duplicate_rows(self):
        sample = {"id": "a" * 32, "sequence": 1}
        line = f"TFTM1 {sample['id']} 1 0 100 3 2 1 0 8"
        unrelated = line.replace(sample["id"], "b" * 32)
        self.assertEqual(len(fixture_logs(f"{unrelated}\n{line}", [sample])), 1)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            fixture_logs(f"{line}\n{line}", [sample])
        with self.assertRaisesRegex(ValueError, "mismatched"):
            fixture_logs(line.replace(" 1 0 100 ", " 2 0 100 "), [sample])

    def test_export_scopes_logcat_to_transport_tag_and_session(self):
        sample = {"id": "a" * 32, "sequence": 1}
        row = f"TFTM1 {sample['id']} 1 0 100 3 2 1 0 8"
        unrelated = row.replace(sample["id"], "b" * 32)
        with TemporaryDirectory() as scratch, patch("owned_telemetry.read_session", return_value=[sample]), \
                patch("owned_telemetry.device_catalog", return_value=[{"id": 15}, {"id": 16}]), \
                patch("owned_telemetry.Pilot") as scoped:
            output = Path(scratch) / "fixture.log"
            scoped.return_value.command.side_effect = ["2000", f"{unrelated}\r\n{row}\r\n"]
            self.assertEqual(export_log(Pilot("adb", "ares"), Path(scratch), output, 16), 1)
            scoped.assert_called_once_with("adb", "ares", ("-t", "16"))
            scoped.return_value.command.assert_called_with(
                "logcat", "-b", "main", "-t", "4096", "-v", "raw", "-s", "TFTCoachFixture:I", timeout=10)
            self.assertEqual(output.read_bytes(), (row + "\n").encode("ascii"))


if __name__ == "__main__":
    unittest.main()
