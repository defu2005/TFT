"""Tests for the read-only branch archive dry-run reporter."""

import io
import json
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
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
| Branch | SHA | Count |
|---|---|---|
| `table-branch` | `deadbeef` | `152` |
## Protected / Active Branches
- `master`
""")
        self.assertTrue({"feature/one", "table-branch", "master"}.issubset(names))
        self.assertNotIn("152", names)
        self.assertNotIn("deadbeef", names)
        self.assertEqual(protected, {"master"})

    def test_default_plan_exists_and_parses(self):
        plan_path = archive.ROOT / archive.DEFAULT_PLAN
        text = plan_path.read_text(encoding="utf-8")
        names, protected = archive.parse_plan(text)
        self.assertTrue(names)
        self.assertFalse(any(token.isdigit() for token in names))
        self.assertEqual(protected, {"master", "integration/monorepo-v2", "codex/ram-region-errors"})

    def test_hardcoded_protection_floor_and_diverged_unmerged_guards(self):
        refs = {
            "master": {"remote_sha": "1" * 40},
            "main": {"remote_sha": "2" * 40},
            "codex/ram-region-errors": {"remote_sha": "3" * 40},
            "integration/monorepo-v2": {"remote_sha": "4" * 40},
            "feat/unmerged": {"remote_sha": "5" * 40},
            "feat/diverged": {"remote_sha": "6" * 40, "local_sha": "7" * 40},
            "feat/worktree-open": {"remote_sha": "8" * 40},
            "feat/clean-merged": {"remote_sha": "9" * 40},
        }
        report = archive.build_report(
            Path("docs", "branch-archive-plan.md"),
            "# Empty plan without protected section\n",
            refs,
            extra_protected={"feat/worktree-open"},
            unmerged_branches={"feat/unmerged"},
        )
        self.assertEqual(report["plan"], "docs/branch-archive-plan.md")
        self.assertEqual(report["dry_run_commands"], [f"git tag archive/feat/clean-merged {'9' * 40}"])
        by_branch = {row["branch"]: row for row in report["branches"]}
        for pinned in ("master", "main", "codex/ram-region-errors", "integration/monorepo-v2", "feat/worktree-open"):
            self.assertTrue(by_branch[pinned]["protected"])
            self.assertIsNone(by_branch[pinned]["tag_sha"])
        self.assertTrue(by_branch["feat/unmerged"]["unmerged"])
        self.assertTrue(by_branch["feat/diverged"]["diverged"])
        self.assertIsNone(by_branch["feat/diverged"]["tag_sha"])

    def test_execute_mode_requires_explicit_approval_and_ci_confirmations(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan = root / "plan.md"
            plan.write_text("- `master`\n", encoding="utf-8")
            err = io.StringIO()
            with redirect_stderr(err):
                rc = archive.main(["--repo", str(root), "--plan", str(plan), "--execute"])
            self.assertEqual(rc, 2)
            self.assertIn("--execute requires both --confirm-po-approval and --confirm-ci-green", err.getvalue())

            bad_prs = root / "bad_prs.json"
            bad_prs.write_text('{"message": "API rate limit"}', encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "JSON list"):
                archive.read_open_pr_branches(bad_prs, allow_unavailable=False)


class ArchiveBranchesIntegrationTests(unittest.TestCase):
    @staticmethod
    def _git(cwd: Path, *args: str) -> str:
        res = subprocess.run(
            ["git", *args],
            cwd=cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        )
        return res.stdout.strip()

    def _setup_fixture_repo(self, tmp_path: Path):
        bare = tmp_path / "origin.git"
        work = tmp_path / "work"
        wt = tmp_path / "wt-ram"
        self._git(tmp_path, "init", "--bare", str(bare))
        self._git(tmp_path, "clone", str(bare), str(work))
        self._git(work, "config", "user.email", "test@example.com")
        self._git(work, "config", "user.name", "Test User")
        self._git(work, "checkout", "-b", "master")
        (work / "README.md").write_text("root\n", encoding="utf-8")
        self._git(work, "add", "README.md")
        self._git(work, "commit", "-m", "root")
        self._git(work, "push", "-u", "origin", "master")

        def mkbranch(name: str, msg: str, *, push: bool = True, base: str = "master", back_to_master: bool = True):
            self._git(work, "checkout", "-b", name, base)
            (work / f"{name.replace('/', '_')}.txt").write_text(msg + "\n", encoding="utf-8")
            self._git(work, "add", ".")
            self._git(work, "commit", "-m", msg)
            if push:
                self._git(work, "push", "-u", "origin", name)
            if back_to_master:
                self._git(work, "checkout", "master")

        mkbranch("integration/monorepo-v2", "integration")
        mkbranch("feat/old-1", "old1")
        mkbranch("feat/old-2", "old2")
        mkbranch("feat/pr-open", "open-pr")
        mkbranch("codex/ram-region-errors", "ram")
        self._git(work, "checkout", "master")
        for b in ("integration/monorepo-v2", "feat/old-1", "feat/old-2", "feat/pr-open"):
            self._git(work, "merge", "--no-ff", b, "-m", f"merge {b}")
        self._git(work, "push", "origin", "master")

        mkbranch("native-a06-damage", "unmerged-a06", base="master")
        mkbranch("feat/local-wip", "pushed-commit", base="master", back_to_master=False)
        (work / "local_ahead.txt").write_text("local ahead\n", encoding="utf-8")
        self._git(work, "add", "local_ahead.txt")
        self._git(work, "commit", "-m", "unpushed local commit")
        self._git(work, "checkout", "master")
        self._git(work, "worktree", "add", str(wt), "codex/ram-region-errors")

        plan_file = work / "plan.md"
        plan_file.write_text(
            "## Protected / Active Branches\n- `master`\n- `integration/monorepo-v2`\n- `codex/ram-region-errors`\n",
            encoding="utf-8",
        )
        prs_file = tmp_path / "open_prs.json"
        prs_file.write_text(json.dumps([{"headRefName": "feat/pr-open"}]), encoding="utf-8")
        self._git(work, "add", "plan.md")
        self._git(work, "commit", "-m", "add plan")
        self._git(work, "push", "origin", "master")
        return bare, work, wt, plan_file, prs_file

    def _remote_branches(self, bare: Path) -> set[str]:
        out = self._git(bare, "for-each-ref", "--format=%(refname:short)", "refs/heads")
        return {line.strip() for line in out.splitlines() if line.strip()}

    def _remote_tags(self, bare: Path) -> set[str]:
        out = self._git(bare, "for-each-ref", "--format=%(refname:short)", "refs/tags")
        return {line.strip() for line in out.splitlines() if line.strip()}

    def test_bare_remote_dry_run_execute_tag_only_collision_and_idempotency(self):
        with tempfile.TemporaryDirectory() as tmp:
            bare, work, _wt, plan_file, prs_file = self._setup_fixture_repo(Path(tmp))

            # 1. Default dry-run creates zero tags and deletes nothing.
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = archive.main([
                    "--repo", str(work), "--plan", str(plan_file),
                    "--open-prs-file", str(prs_file), "--json",
                ])
            self.assertEqual(rc, 0)
            dry_report = json.loads(buf.getvalue())
            self.assertFalse(dry_report["mutations_executed"])
            self.assertEqual(self._remote_tags(bare), set())
            self.assertEqual(
                set(cmd.split()[2] for cmd in dry_report["dry_run_commands"]),
                {"archive/feat/old-1", "archive/feat/old-2"},
            )

            # 2. Collision abort before any tag push or branch deletion.
            root_sha = self._git(work, "rev-parse", "HEAD")
            self._git(work, "tag", "archive/feat/old-1", root_sha)
            err = io.StringIO()
            with redirect_stderr(err):
                rc = archive.main([
                    "--repo", str(work), "--plan", str(plan_file),
                    "--open-prs-file", str(prs_file), "--execute",
                    "--confirm-po-approval", "--confirm-ci-green", "--delete-remote",
                ])
            self.assertEqual(rc, 2)
            self.assertEqual(self._remote_tags(bare), set())
            self.assertIn("feat/old-1", self._remote_branches(bare))
            self._git(work, "tag", "-d", "archive/feat/old-1")

            # 2b. Collision on later branch (feat/old-2) must abort cleanly before tagging feat/old-1 locally.
            self._git(work, "tag", "archive/feat/old-2", root_sha)
            with redirect_stderr(io.StringIO()):
                rc = archive.main([
                    "--repo", str(work), "--plan", str(plan_file),
                    "--open-prs-file", str(prs_file), "--execute",
                    "--confirm-po-approval", "--confirm-ci-green",
                ])
            self.assertEqual(rc, 2)
            self.assertNotIn("archive/feat/old-1", self._git(work, "tag", "--list", "archive/*").splitlines())
            self._git(work, "tag", "-d", "archive/feat/old-2")

            # 2c. Dirty working tree aborts --execute before touching refs.
            dirty_file = work / "untracked_dirty.tmp"
            dirty_file.write_text("dirty", encoding="utf-8")
            with redirect_stderr(io.StringIO()):
                rc = archive.main([
                    "--repo", str(work), "--plan", str(plan_file),
                    "--open-prs-file", str(prs_file), "--execute",
                    "--confirm-po-approval", "--confirm-ci-green",
                ])
            self.assertEqual(rc, 2)
            dirty_file.unlink()

            # 3. --tag-only pushes annotated tags and leaves remote branches untouched.
            out_tag = io.StringIO()
            with redirect_stdout(out_tag):
                rc = archive.main([
                    "--repo", str(work), "--plan", str(plan_file),
                    "--open-prs-file", str(prs_file), "--execute",
                    "--confirm-po-approval", "--confirm-ci-green", "--tag-only", "--json",
                ])
            self.assertEqual(rc, 0)
            tag_report = json.loads(out_tag.getvalue())
            self.assertEqual(set(tag_report["tags_pushed"]), {"archive/feat/old-1", "archive/feat/old-2"})
            self.assertEqual(tag_report["deleted_remote_branches"], [])
            self.assertIn("feat/old-1", self._remote_branches(bare))

            # 4. --delete-remote with --batch-size 1 reuses synced tags and prunes only merged/unprotected branches.
            out_del = io.StringIO()
            with redirect_stdout(out_del):
                rc = archive.main([
                    "--repo", str(work), "--plan", str(plan_file),
                    "--open-prs-file", str(prs_file), "--execute",
                    "--confirm-po-approval", "--confirm-ci-green",
                    "--delete-remote", "--batch-size", "1", "--json",
                ])
            self.assertEqual(rc, 0)
            del_report = json.loads(out_del.getvalue())
            self.assertEqual(del_report["tags_already_synced"], 2)
            self.assertEqual(set(del_report["deleted_remote_branches"]), {"feat/old-1", "feat/old-2"})
            remaining = self._remote_branches(bare)
            self.assertEqual(
                remaining,
                {"master", "integration/monorepo-v2", "codex/ram-region-errors", "feat/pr-open", "native-a06-damage", "feat/local-wip"},
            )
            self.assertEqual(self._remote_tags(bare), {"archive/feat/old-1", "archive/feat/old-2"})


if __name__ == "__main__":
    unittest.main()
