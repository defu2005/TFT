"""Synthetic storage accounting tests, independent of device transport."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from fixture_history import archive_budget, history_bytes


class FixtureHistoryTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.old = self.root / ("a" * 32)
        self.old.mkdir()
        self.current = self.root / ("b" * 32)
        self.current.mkdir()
        (self.old / "one.tftsnap").write_bytes(b"a" * 40)
        (self.current / "two.tftsnap").write_bytes(b"b" * 20)
        (self.current / "session.json").write_bytes(b"metadata")
        (self.current / "unfinished.tmp").write_bytes(b"pending")

    def test_counts_committed_archives_across_sessions(self):
        self.assertEqual(history_bytes(self.root), 60)
        self.assertEqual(archive_budget(self.root, 50, 100), dict(
            history_archive_bytes=60, history_limit_bytes=100, remaining_archive_bytes=40))

    def test_counts_committed_delta_archives(self):
        (self.old / (("d" * 32) + "." + ("e" * 32) + ".delta")).write_bytes(b"d" * 25)
        (self.old / "unrelated.delta").write_bytes(b"ignore")
        self.assertEqual(history_bytes(self.root), 85)
        self.assertEqual(archive_budget(self.root, 100, 100)["remaining_archive_bytes"], 15)

    def test_session_limit_smaller(self):
        self.assertEqual(archive_budget(self.root, 10, 100)["remaining_archive_bytes"], 10)

    def test_exhausted_and_disabled(self):
        self.assertEqual(archive_budget(self.root, 50, 60)["remaining_archive_bytes"], 0)
        self.assertEqual(archive_budget(self.root, 50, 30)["remaining_archive_bytes"], 0)
        self.assertEqual(archive_budget(self.root, 50, 0)["remaining_archive_bytes"], 50)
        self.assertEqual(history_bytes(self.root), 60)

    def test_invalid_limit(self):
        for value in (-1, 1.5, True):
            with self.assertRaises(ValueError):
                archive_budget(self.root, 50, value)

    def test_ignores_unrelated_directories_and_symlinks(self):
        unrelated = self.root / "unrelated"
        unrelated.mkdir()
        target = unrelated / "outside.tftsnap"
        target.write_bytes(b"outside")
        try:
            (self.old / "link.tftsnap").symlink_to(target)
            (self.root / ("c" * 32)).symlink_to(unrelated, target_is_directory=True)
        except (NotImplementedError, OSError):
            self.skipTest("symlinks unavailable")
        self.assertEqual(history_bytes(self.root), 60)


if __name__ == "__main__":
    unittest.main()
