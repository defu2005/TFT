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

        # Valid branch named release/HEAD must not be dropped by remote HEAD alias filtering.
        head_branch_out = "refs/remotes/origin/HEAD\t" + "0" * 40 + "\nrefs/remotes/origin/release/HEAD\t" + "1" * 40
        with mock.patch.object(archive.subprocess, "run", return_value=mock.Mock(stdout=head_branch_out)):
            self.assertEqual(archive.read_refs(Path("repo")), {"release/HEAD": {"remote_sha": "1" * 40}})

    def test_plan_tables_and_branch_names_are_parsed_cleanly(self):
        names, protected = archive.parse_plan("""## Inventory
`feature/one`
| Branch | SHA | Count |
|---|---|---|
| `table-branch` | `deadbeef` | `152` |
||ignored-cell1|
## Protected / Active Branches
- `master`
- `123`
| Branch | State |
|---|---|
| `name` | active |
| `protected-row` | `cafebabe` |
""")
        self.assertTrue({"feature/one", "table-branch", "master", "123", "name", "protected-row"}.issubset(names))
        self.assertNotIn("152", names)
        self.assertNotIn("deadbeef", names)
        self.assertNotIn("ignored-cell1", names)
        self.assertEqual(protected, {"master", "123", "name", "protected-row"})
        self.assertNotIn("cafebabe", protected)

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

            missing_head_prs = root / "missing_head.json"
            missing_head_prs.write_text('[{"number": 42}]', encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "headRefName"):
                archive.read_open_pr_branches(missing_head_prs, allow_unavailable=False)

            empty_prs = root / "empty.json"
            empty_prs.write_text("[]", encoding="utf-8")
            self.assertEqual(archive.read_open_pr_branches(empty_prs), (set(), True))

    def test_github_remote_resolution_and_eligible_only_df_and_root_archive_tag(self):
        with mock.patch.object(
            archive, "_run_git", return_value=mock.Mock(returncode=0, stdout="https://github.com/team/tools.v2.git\n")
        ):
            self.assertEqual(archive._resolve_github_repo(Path("."), "upstream"), "team/tools.v2")
        with mock.patch.object(
            archive, "_run_git", return_value=mock.Mock(returncode=0, stdout="https://gitlab.example.com/team/repo.git\n")
        ):
            with self.assertRaisesRegex(RuntimeError, "supported GitHub"):
                archive._resolve_github_repo(Path("."), "upstream")

        # Protected child topic/sub must NOT create a D/F false positive for eligible topic.
        report = archive.build_report(
            Path("plan.md"),
            "## Protected / Active Branches\n- `master`\n- `topic/sub`\n",
            {"topic": {"remote_sha": "1" * 40}, "topic/sub": {"remote_sha": "2" * 40}},
        )
        self.assertEqual(report["conflicts"], [])
        self.assertEqual(report["dry_run_commands"], [f"git tag archive/topic {'1' * 40}"])

        # Exact root refs/tags/archive (key "") blocks archive/topic cleanly.
        root_conflict = archive.build_report(
            Path("plan.md"),
            "## Protected / Active Branches\n- `master`\n",
            {"topic": {"remote_sha": "1" * 40}},
            existing_tags={"": {"remote_sha": "9" * 40}},
        )
        self.assertTrue(root_conflict["conflicts"][0]["df_conflict"])
        self.assertEqual(root_conflict["dry_run_commands"], [])

        # Allowlist preserves literal names (origin/topic stays origin/topic, never silently matches topic).
        with tempfile.TemporaryDirectory() as tmp2:
            al_path = Path(tmp2) / "allowlist.json"
            al_path.write_text('["origin/topic", "feat/old-1"]', encoding="utf-8")
            loaded = archive.read_delete_allowlist(al_path)
            self.assertIn("origin/topic", loaded)
            self.assertNotIn("topic", loaded)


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
        self._git(bare, "config", "user.email", "test@example.com")
        self._git(bare, "config", "user.name", "Test User")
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
        mkbranch("feat/keep-merged", "keep-merged")
        mkbranch("feat/pr-open", "open-pr")
        mkbranch("codex/ram-region-errors", "ram")
        self._git(work, "checkout", "master")
        for b in ("integration/monorepo-v2", "feat/old-1", "feat/old-2", "feat/keep-merged", "feat/pr-open"):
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
            allowlist_file = Path(tmp) / "delete_allowlist.json"
            allowlist_file.write_text(json.dumps(["feat/old-1", "feat/old-2", "feat/pr-open"]), encoding="utf-8")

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
                {"archive/feat/old-1", "archive/feat/old-2", "archive/feat/keep-merged"},
            )

            # 2. Collision abort before any tag push or branch deletion.
            root_sha = self._git(work, "rev-parse", "HEAD")
            self._git(work, "tag", "archive/feat/old-1", root_sha)
            err = io.StringIO()
            with redirect_stderr(err):
                rc = archive.main([
                    "--repo", str(work), "--plan", str(plan_file),
                    "--open-prs-file", str(prs_file), "--execute",
                    "--confirm-po-approval", "--confirm-ci-green",
                    "--delete-remote", "--delete-allowlist-file", str(allowlist_file),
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
            self.assertEqual(self._git(work, "tag", "--list", "archive/*").splitlines(), ["archive/feat/old-2"])
            self._git(work, "tag", "-d", "archive/feat/old-2")

            # 2c. Dirty working tree aborts --execute before touching any local archive tag refs.
            dirty_file = work / "untracked_dirty.tmp"
            dirty_file.write_text("dirty", encoding="utf-8")
            before_tags = self._git(work, "tag", "--list", "archive/*")
            dirty_err = io.StringIO()
            with redirect_stderr(dirty_err):
                rc = archive.main([
                    "--repo", str(work), "--plan", str(plan_file),
                    "--open-prs-file", str(prs_file), "--execute",
                    "--confirm-po-approval", "--confirm-ci-green",
                ])
            self.assertEqual(rc, 2)
            self.assertIn("dirty working tree", dirty_err.getvalue())
            self.assertEqual(self._git(work, "tag", "--list", "archive/*"), before_tags)
            dirty_file.unlink()

            # 2d. Missing required integration ref aborts --execute cleanly.
            missing_err = io.StringIO()
            with redirect_stderr(missing_err):
                rc = archive.main([
                    "--repo", str(work), "--plan", str(plan_file),
                    "--open-prs-file", str(prs_file), "--integration-branch", "does-not-exist",
                    "--execute", "--confirm-po-approval", "--confirm-ci-green",
                ])
            self.assertEqual(rc, 2)
            self.assertIn("missing", missing_err.getvalue())

            # 2e. Remote-only pre-existing matching tag counts as synced cleanly without local tag collision.
            keep_sha = self._git(work, "rev-parse", "refs/remotes/origin/feat/keep-merged")
            self._git(bare, "tag", "-a", "archive/feat/keep-merged", keep_sha, "-m", "remote-only")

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
            self.assertEqual(tag_report["tags_already_synced"], 1)
            self.assertEqual(tag_report["deleted_remote_branches"], [])
            self.assertIn("feat/old-1", self._remote_branches(bare))

            # 4. --delete-remote with --batch-size 1 requires allowlist, preserves unlisted feat/keep-merged.
            out_del = io.StringIO()
            with redirect_stdout(out_del):
                rc = archive.main([
                    "--repo", str(work), "--plan", str(plan_file),
                    "--open-prs-file", str(prs_file), "--execute",
                    "--confirm-po-approval", "--confirm-ci-green",
                    "--delete-remote", "--delete-allowlist-file", str(allowlist_file),
                    "--batch-size", "1", "--json",
                ])
            self.assertEqual(rc, 0)
            del_report = json.loads(out_del.getvalue())
            self.assertEqual(del_report["tags_already_synced"], 3)
            self.assertEqual(set(del_report["deleted_remote_branches"]), {"feat/old-1", "feat/old-2"})
            remaining = self._remote_branches(bare)
            self.assertEqual(
                remaining,
                {
                    "master", "integration/monorepo-v2", "codex/ram-region-errors",
                    "feat/keep-merged", "feat/pr-open", "native-a06-damage", "feat/local-wip",
                },
            )
            self.assertEqual(
                self._remote_tags(bare),
                {"archive/feat/old-1", "archive/feat/old-2", "archive/feat/keep-merged"},
            )

            # 5. SHA lease prevents deleting a remote branch whose tip advanced after check.
            second_clone = Path(tmp) / "work2"
            self._git(Path(tmp), "clone", str(bare), str(second_clone))
            self._git(second_clone, "config", "user.email", "other@example.com")
            self._git(second_clone, "config", "user.name", "Other User")
            self._git(second_clone, "checkout", "feat/keep-merged")
            (second_clone / "race.txt").write_text("concurrent push\n", encoding="utf-8")
            self._git(second_clone, "add", "race.txt")
            self._git(second_clone, "commit", "-m", "race push")
            self._git(second_clone, "push", "origin", "feat/keep-merged")

            # Report still holds stale keep_sha from before concurrent push: lease must fail and preserve race commit.
            stale_report = {
                "open_prs_verified": True,
                "conflicts": [],
                "branches": [{
                    "branch": "feat/keep-merged",
                    "remote_sha": keep_sha,
                    "protected": False,
                    "unmerged": False,
                    "diverged": False,
                    "tag_sha": keep_sha,
                }],
            }
            with self.assertRaises(subprocess.CalledProcessError):
                archive.execute_archive(
                    stale_report,
                    cwd=work,
                    delete_remote=True,
                    delete_allowlist={"feat/keep-merged"},
                )
            self.assertIn("feat/keep-merged", self._remote_branches(bare))

            # 6. Default --base follows --remote (branch merged into origin/master only is unmerged on upstream/master).
            self._git(work, "remote", "add", "upstream", str(bare))
            self._git(work, "fetch", "upstream")
            self._git(work, "checkout", "-b", "feat/fork-only", "master")
            (work / "fork_only.txt").write_text("fork only\n", encoding="utf-8")
            self._git(work, "add", "fork_only.txt")
            self._git(work, "commit", "-m", "fork only")
            self._git(work, "push", "-u", "upstream", "feat/fork-only")
            self._git(work, "push", "-u", "origin", "feat/fork-only")
            self._git(work, "checkout", "master")
            self._git(work, "merge", "--no-ff", "feat/fork-only", "-m", "merge fork-only on origin only")
            self._git(work, "push", "origin", "master")
            # Intentionally update ONLY refs/remotes/origin/master without pushing/fetching upstream/master.
            buf_up = io.StringIO()
            with redirect_stdout(buf_up):
                rc = archive.main([
                    "--repo", str(work), "--remote", "upstream", "--plan", str(plan_file),
                    "--open-prs-file", str(prs_file), "--json",
                ])
            self.assertEqual(rc, 0)
            up_report = json.loads(buf_up.getvalue())
            by_up = {r["branch"]: r for r in up_report["branches"]}
            self.assertFalse(by_up["integration/monorepo-v2"]["unmerged"])
            self.assertTrue(by_up["feat/fork-only"]["unmerged"])
            self.assertTrue(by_up["native-a06-damage"]["unmerged"])


if __name__ == "__main__":
    unittest.main()
