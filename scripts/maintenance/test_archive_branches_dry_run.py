"""Tests for the read-only branch archive dry-run reporter."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import archive_branches_dry_run as archive


class ArchiveBranchesDryRunTests(unittest.TestCase):
    def test_output_is_deterministic_and_excludes_protected_branches(self):
        plan = """## Protected / Active Branches
- `master`
- `integration/monorepo-v2`
"""
        refs = {
            "z-feature": {"remote_sha": "z" * 40},
            "master": {"remote_sha": "a" * 40, "local_sha": "b" * 40},
            "integration/monorepo-v2": {"remote_sha": "c" * 40},
        }
        first = archive.build_report(Path("plan.md"), plan, refs)
        second = archive.build_report(Path("plan.md"), plan, dict(reversed(list(refs.items()))))
        self.assertEqual(json.dumps(first, sort_keys=True), json.dumps(second, sort_keys=True))
        self.assertEqual(first["dry_run_commands"], [f"git tag archive/z-feature {'z' * 40}"])
        self.assertFalse(first["mutations_executed"])

    def test_ref_inventory_uses_read_only_command_only(self):
        output = "refs/remotes/origin/feature\t" + "1" * 40 + "\nrefs/heads/feature\t" + "2" * 40 + "\nrefs/remotes/origin/HEAD\t" + "3" * 40
        with mock.patch.object(archive.subprocess, "run", return_value=mock.Mock(stdout=output)) as run:
            refs = archive.read_refs(Path("repo"))
        self.assertEqual(refs, {"feature": {"remote_sha": "1" * 40, "local_sha": "2" * 40}})
        args = run.call_args.args[0]
        self.assertEqual(args[:2], ["git", "for-each-ref"])
        self.assertFalse(any(word in args for word in ("push", "tag", "branch", "delete", "-d", "-D")))

    def test_tag_named_master_does_not_change_local_branch_name(self):
        output = "refs/tags/master\t" + "0" * 40 + "\nrefs/heads/master\t" + "1" * 40
        with mock.patch.object(archive.subprocess, "run", return_value=mock.Mock(stdout=output)):
            refs = archive.read_refs(Path("repo"))
        self.assertEqual(refs, {"master": {"local_sha": "1" * 40}})

    def test_plan_tables_and_branch_names_are_parsed_cleanly(self):
        names, protected = archive.parse_plan("""## Inventory
`feature/one`
| Branch | SHA |
|---|---|
| `table-branch` | `deadbeef` |
## Protected / Active Branches
- `master`
""")
        self.assertTrue({"feature/one", "table-branch", "master"}.issubset(names))
        self.assertEqual(protected, {"master"})

    def test_default_plan_exists_and_parses(self):
        plan_path = archive.ROOT / archive.DEFAULT_PLAN
        text = plan_path.read_text(encoding="utf-8")
        names, protected = archive.parse_plan(text)
        self.assertTrue(names)
        self.assertTrue({"master", "integration/monorepo-v2", "codex/ram-region-errors"}.issubset(protected))
        self.assertEqual(protected, {"master", "integration/monorepo-v2", "codex/ram-region-errors"})


if __name__ == "__main__":
    unittest.main()
