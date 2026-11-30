from contextlib import closing
import csv
import io
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from offline_evidence import COLUMNS, MAX_ROWS, analyze, parse_perfetto, perfetto_sql

PACKAGE = "org.example.app"


def csv_output(rows):
    stream = io.StringIO()
    writer = csv.writer(stream)
    writer.writerow(COLUMNS)
    writer.writerows(rows)
    return stream.getvalue()


class OfflineEvidenceTests(unittest.TestCase):
    def test_perfetto_trace_health_distinguishes_missing_counters_and_loss(self):
        from offline_evidence import perfetto_trace_health
        header = ["health", "observed"]
        for counters, expected in ((["0", "0"], "unknown"), (["0", "1"], "no_loss_reported"),
                                   (["3", "1"], "loss_or_error")):
            self.assertEqual(perfetto_trace_health([header, counters])["status"], expected)
    def test_sql_filters_exact_package_and_child_names(self):
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE TABLE memory_rss_and_swap_per_process (ts, upid, pid, process_name, anon_rss, file_rss, shmem_rss, swap)")
            for index, name in enumerate([PACKAGE, PACKAGE + ":worker", PACKAGE + "2", "other.app"]):
                db.execute("INSERT INTO memory_rss_and_swap_per_process VALUES (?, ?, 12, ?, 0, NULL, 4, 8)",
                           (10 + index, index, name))
            rows = db.execute(perfetto_sql(PACKAGE).split("; ", 1)[1]).fetchall()
        self.assertEqual([row[3] for row in rows], [PACKAGE, PACKAGE + ":worker"])
        with self.assertRaises(ValueError):
            perfetto_sql("org.example.app' OR 1=1 --")

    def test_csv_nulls_zero_and_precision(self):
        rows, truncated = parse_perfetto(csv_output([["9007199254740993", "1", "12", PACKAGE, "0", "NULL", "4", ""]]), PACKAGE)
        self.assertEqual(rows[0], ["9007199254740993", "1", "12", PACKAGE, "0", None, "4", None])
        self.assertFalse(truncated)
        self.assertEqual(parse_perfetto(csv_output([]), PACKAGE), ([], False))
        with self.assertRaises(ValueError):
            parse_perfetto(csv_output([["0", "1", "2", "other.app", "0", "0", "0", "0"]]), PACKAGE)

    def test_truncation_is_explicit(self):
        row = ["10", "1", "12", PACKAGE, "0", "1", "2", "3"]
        rows, truncated = parse_perfetto(csv_output([row] * (MAX_ROWS + 1)), PACKAGE)
        self.assertEqual(len(rows), MAX_ROWS)
        self.assertTrue(truncated)

    def test_offline_provenance_and_lldb_fixed_commands(self):
        with TemporaryDirectory() as directory:
            evidence = Path(directory) / "sample.elf"
            evidence.write_bytes(b"local sample")
            with patch("offline_evidence.run_tool", side_effect=["lldb version test\n", "module information\n"]) as tool:
                report = analyze("lldb", evidence, Path(directory) / "lldb")
            self.assertFalse(report["raw_capture"])
            self.assertEqual(report["scope"], "offline_metadata")
            self.assertEqual(report["source"]["size_bytes"], 12)
            self.assertEqual(len(report["source"]["sha256"]), 64)
            args = tool.call_args.args
            self.assertIn("--no-lldbinit", args)
            self.assertIn("target modules list -u -A -b", args)
            self.assertNotIn("--attach-pid", args)

    def test_rejects_changed_evidence(self):
        with TemporaryDirectory() as directory:
            evidence = Path(directory) / "trace"
            evidence.write_bytes(b"before")

            def change(*args):
                evidence.write_bytes(b"after")
                return csv_output([])

            with patch("offline_evidence.run_tool", side_effect=lambda *args: "version" if args[-1] == "--version" else change()):
                with self.assertRaisesRegex(ValueError, "changed"):
                    analyze("perfetto", evidence, Path(directory) / "tp", PACKAGE)


if __name__ == "__main__":
    unittest.main()
