"""Read-only inventory, dry-run plan, and guarded execution for branch archival."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import urllib.request
from pathlib import Path
from typing import Iterable


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PLAN = Path("docs/branch-archive-plan.md")
REF_FORMAT = "%(refname)%09%(objectname)"
TAG_REF_FORMAT = "%(refname)%09%(*objectname)%09%(objectname)"
PROTECTED_SECTION = re.compile(
    r"Protected\s*/\s*Active.*?(?=\n\s*(?:[-*+]\s+\*\*Superseded\b|## )|\Z)",
    re.IGNORECASE | re.DOTALL,
)
CODE_SPAN = re.compile(r"`([^`]+)`")
HARDCODED_PROTECTED_BRANCHES = frozenset(
    {"master", "main", "codex/ram-region-errors", "integration/monorepo-v2"}
)


def _run_git(
    args: list[str],
    *,
    cwd: Path = ROOT,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=check,
        shell=False,
    )


def _branch_name(value: str, *, allow_numeric: bool = False) -> str | None:
    """Normalize a branch/ref token; ignore tags, paths, and optionally pure numeric counts."""
    value = value.strip().strip(".,;:()[]{}")
    if value.startswith("origin/"):
        value = value[len("origin/") :]
    if not value or (not allow_numeric and value.isdigit()):
        return None
    if value.startswith(("refs/", "archive/")) or ".." in value or " " in value:
        return None
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]*", value):
        return None
    if value.endswith("/") or "//" in value or value.endswith(".lock"):
        return None
    return value


def _table_first_cell(line: str) -> str:
    """Extract Column 0 from a Markdown table row, preserving empty leading cells."""
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    return stripped.split("|", 1)[0].strip().strip("`")


def _extract_names_from_lines(lines: Iterable[str], *, allow_numeric: bool) -> set[str]:
    extracted: set[str] = set()
    rows = list(lines)
    for idx, line in enumerate(rows):
        if "|" in line:
            if re.search(r"^\s*\|?\s*:?-{2,}", line):
                continue
            next_line = rows[idx + 1] if idx + 1 < len(rows) else ""
            if "|" in next_line and re.search(r"^\s*\|?\s*:?-{2,}", next_line):
                continue
            cell0 = _table_first_cell(line)
            if not cell0:
                continue
            name = _branch_name(cell0, allow_numeric=allow_numeric)
            if name:
                extracted.add(name)
            continue
        for token in CODE_SPAN.findall(line):
            name = _branch_name(token, allow_numeric=allow_numeric)
            if name:
                extracted.add(name)
    return extracted


def parse_plan(text: str) -> tuple[set[str], set[str]]:
    """Return explicitly named branches and branches marked protected in the plan."""
    names = _extract_names_from_lines(text.splitlines(), allow_numeric=False)
    match = PROTECTED_SECTION.search(text)
    protected: set[str] = set()
    if match:
        protected = _extract_names_from_lines(match.group(0).splitlines(), allow_numeric=True)
        names |= {n for n in protected if n.isdigit()}
    return names, protected


def read_refs(cwd: Path = ROOT, remote: str = "origin") -> dict[str, dict[str, str]]:
    """Read local and remote branch refs with git; this command does not mutate the repo."""
    result = subprocess.run(
        ["git", "for-each-ref", f"--format={REF_FORMAT}", f"refs/remotes/{remote}", "refs/heads"],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    refs: dict[str, dict[str, str]] = {}
    remote_prefix = f"refs/remotes/{remote}/"
    local_prefix = "refs/heads/"
    for line in result.stdout.splitlines():
        if "\t" not in line:
            continue
        ref, sha = line.split("\t", 1)
        if ref == f"refs/remotes/{remote}/HEAD":
            continue
        if ref.startswith(remote_prefix):
            is_remote = True
            branch = ref[len(remote_prefix) :]
        elif ref.startswith(local_prefix):
            is_remote = False
            branch = ref[len(local_prefix) :]
        else:
            continue
        entry = refs.setdefault(branch, {})
        entry["remote_sha" if is_remote else "local_sha"] = sha
    return refs


def read_worktree_branches(cwd: Path = ROOT) -> set[str]:
    """Return every local branch checked out in the main repo or linked worktrees."""
    res = _run_git(["worktree", "list", "--porcelain"], cwd=cwd, check=True)
    checked_out: set[str] = set()
    for line in res.stdout.splitlines():
        if line.startswith("branch refs/heads/"):
            checked_out.add(line[len("branch refs/heads/") :].strip())
    head_res = _run_git(["symbolic-ref", "--quiet", "--short", "HEAD"], cwd=cwd, check=False)
    if head_res.returncode == 0 and head_res.stdout.strip():
        checked_out.add(head_res.stdout.strip())
    return checked_out


def is_dirty_worktree(cwd: Path = ROOT) -> bool:
    """Return True if the working tree has staged, unstaged, or untracked changes."""
    res = _run_git(["status", "--porcelain"], cwd=cwd, check=True)
    return bool(res.stdout.strip())


def read_archive_tags(
    cwd: Path = ROOT,
    *,
    remote: str = "origin",
    check_remote: bool = False,
) -> dict[str, dict[str, str]]:
    """Return peeled commit SHAs for existing local/remote archive tags including root refs/tags/archive."""
    tags: dict[str, dict[str, str]] = {}
    local_res = _run_git(
        ["for-each-ref", f"--format={TAG_REF_FORMAT}", "refs/tags/archive", "refs/tags/archive/*"],
        cwd=cwd,
        check=True,
    )
    prefix = "refs/tags/archive/"
    exact_root = "refs/tags/archive"
    for line in local_res.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        ref = parts[0]
        if ref == exact_root:
            name = ""
        elif ref.startswith(prefix):
            name = ref[len(prefix) :]
        else:
            continue
        peeled = parts[1].strip() or parts[2].strip()
        tags.setdefault(name, {})["local_sha"] = peeled

    if check_remote:
        remote_res = _run_git(
            ["ls-remote", "--tags", remote, "refs/tags/archive", "refs/tags/archive/*"],
            cwd=cwd,
            check=True,
        )
        peeled_map: dict[str, str] = {}
        raw_map: dict[str, str] = {}
        for line in remote_res.stdout.splitlines():
            if "\t" not in line:
                continue
            sha, ref = line.split("\t", 1)
            is_peeled = ref.endswith("^{}")
            base_ref = ref[:-3] if is_peeled else ref
            if base_ref == exact_root:
                name = ""
            elif base_ref.startswith(prefix):
                name = base_ref[len(prefix) :]
            else:
                continue
            if is_peeled:
                peeled_map[name] = sha
            else:
                raw_map[name] = sha
        for name in set(raw_map) | set(peeled_map):
            tags.setdefault(name, {})["remote_sha"] = peeled_map.get(name, raw_map[name])
    return tags


def is_ancestor(ancestor_sha: str, base_sha: str, *, cwd: Path = ROOT) -> bool:
    """Return True when ancestor_sha is merged into base_sha."""
    res = _run_git(["merge-base", "--is-ancestor", ancestor_sha, base_sha], cwd=cwd, check=False)
    return res.returncode == 0


def _resolve_github_repo(cwd: Path, remote: str) -> str:
    res = _run_git(["remote", "get-url", remote], cwd=cwd, check=False)
    url = res.stdout.strip() if res.returncode == 0 else ""
    match = re.search(r"(?:^|[@/])github\.com[:/]([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?/?$", url)
    if not match:
        raise RuntimeError(f"Remote {remote!r} does not point to a supported GitHub repository URL: {url!r}")
    return match.group(1)


def _extract_pr_branches(items: object) -> set[str]:
    if not isinstance(items, list):
        raise ValueError("open PR payload must be a JSON list")
    branches: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("open PR item must be a JSON object")
        head = item.get("head")
        ref = item.get("headRefName") or (head.get("ref") if isinstance(head, dict) else None)
        if not isinstance(ref, str) or not ref.strip():
            raise ValueError(f"open PR item missing usable headRefName/head.ref: {item!r}")
        branches.add(ref.strip())
    return branches


def _fetch_github_open_prs(resolved_repo: str) -> tuple[set[str], int]:
    branches: set[str] = set()
    page = 1
    pages = 0
    while True:
        req = urllib.request.Request(
            f"https://api.github.com/repos/{resolved_repo}/pulls?state=open&per_page=100&page={page}"
        )
        req.add_header("Accept", "application/vnd.github+json")
        req.add_header("User-Agent", "tft-branch-archive")
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        branches |= _extract_pr_branches(raw)
        pages += 1
        if len(raw) < 100:
            break
        page += 1
    return branches, pages


def read_open_pr_branches(
    open_prs_file: Path | None = None,
    *,
    cwd: Path = ROOT,
    remote: str = "origin",
    repo: str | None = None,
    allow_unavailable: bool = False,
) -> tuple[set[str], bool]:
    """Return head branch names of open PRs; fail closed on invalid/inconsistent payloads."""
    try:
        if open_prs_file is not None:
            raw = json.loads(open_prs_file.read_text(encoding="utf-8"))
            return _extract_pr_branches(raw), True
        resolved_repo = repo or _resolve_github_repo(cwd, remote)
        branches, pages = _fetch_github_open_prs(resolved_repo)
        if pages > 1:
            confirm, _ = _fetch_github_open_prs(resolved_repo)
            if confirm != branches:
                raise RuntimeError("Open PR list changed during paginated scan")
        return branches, True
    except Exception as exc:
        if allow_unavailable and open_prs_file is None:
            return set(), False
        raise RuntimeError(f"Failed to verify open PR branches: {exc}") from exc


def read_delete_allowlist(path: Path) -> set[str]:
    """Load an explicit allowlist of branch names approved for remote pruning."""
    raw_text = path.read_text(encoding="utf-8")
    stripped = raw_text.strip()
    if not stripped:
        raise ValueError(f"Empty delete allowlist file: {path}")
    if stripped.startswith("["):
        data = json.loads(stripped)
        if not isinstance(data, list) or any(not isinstance(x, str) or not x.strip() for x in data):
            raise ValueError("Delete allowlist JSON must be a list of non-empty branch strings")
        candidates = [x.strip() for x in data]
    else:
        candidates = [
            line.strip()
            for line in raw_text.splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]
    allowlist: set[str] = set()
    for item in candidates:
        if (
            not item
            or item.startswith(("refs/", "archive/"))
            or ".." in item
            or " " in item
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]*", item)
            or item.endswith("/")
            or "//" in item
            or item.endswith(".lock")
        ):
            raise ValueError(f"Invalid branch name in delete allowlist: {item!r}")
        allowlist.add(item)
    if not allowlist:
        raise ValueError(f"No valid branches in delete allowlist file: {path}")
    return allowlist


def _has_df_conflict(branch: str, existing_names: Iterable[str]) -> bool:
    if "" in existing_names and branch != "":
        return True
    prefix = f"{branch}/"
    for other in existing_names:
        if other == branch or not other:
            continue
        if other.startswith(prefix) or branch.startswith(f"{other}/"):
            return True
    return False


def build_report(
    plan_path: Path,
    text: str,
    refs: dict[str, dict[str, str]],
    *,
    extra_protected: Iterable[str] = (),
    unmerged_branches: Iterable[str] = (),
    existing_tags: dict[str, dict[str, str]] | None = None,
    open_prs_verified: bool = True,
) -> dict:
    """Build deterministic inventory and dry-run archive plan without mutating git."""
    planned, plan_protected = parse_plan(text)
    protected_floor = set(plan_protected) | set(HARDCODED_PROTECTED_BRANCHES) | set(extra_protected)
    unmerged_set = set(unmerged_branches)
    tags_map = existing_tags or {}

    candidates: dict[str, str] = {}
    pre_state: dict[str, tuple[bool, bool, bool, bool, str | None]] = {}
    for name in sorted(refs):
        entry = refs[name]
        local_sha = entry.get("local_sha")
        remote_sha = entry.get("remote_sha")
        sha = remote_sha or local_sha
        diverged = bool(local_sha and remote_sha and local_sha != remote_sha)
        is_protected = name in protected_floor
        is_unmerged = name in unmerged_set
        tag_info = tags_map.get(name, {})
        local_tag_sha = tag_info.get("local_sha")
        remote_tag_sha = tag_info.get("remote_sha")
        existing_tag_sha = remote_tag_sha or local_tag_sha
        tag_conflict = bool(
            sha and any(v and v != sha for v in (local_tag_sha, remote_tag_sha))
        ) or bool(local_tag_sha and remote_tag_sha and local_tag_sha != remote_tag_sha)
        base_ok = bool(sha and not is_protected and not is_unmerged and not diverged and not tag_conflict)
        if base_ok and sha:
            candidates[name] = sha
        pre_state[name] = (is_protected, is_unmerged, diverged, tag_conflict, existing_tag_sha)

    df_universe = set(tags_map) | set(candidates)
    branches = []
    commands = []
    conflicts = []
    for name in sorted(refs):
        entry = refs[name]
        is_protected, is_unmerged, diverged, tag_conflict, existing_tag_sha = pre_state[name]
        is_candidate = name in candidates
        df_conflict = _has_df_conflict(name, df_universe) if is_candidate else False
        eligible = is_candidate and not df_conflict
        sha = candidates.get(name)
        if eligible and sha:
            commands.append(f"git tag archive/{name} {sha}")
        if tag_conflict or (is_candidate and df_conflict):
            conflicts.append({"branch": name, "tag_conflict": tag_conflict, "df_conflict": df_conflict})
        branches.append({
            "branch": name,
            "local_sha": entry.get("local_sha"),
            "remote_sha": entry.get("remote_sha"),
            "protected": is_protected,
            "unmerged": is_unmerged,
            "diverged": diverged,
            "in_plan": name in planned,
            "tag_sha": sha if eligible else None,
            "existing_tag_sha": existing_tag_sha,
            "tag_conflict": tag_conflict,
            "df_conflict": df_conflict,
        })

    return {
        "plan": plan_path.as_posix().replace("\\", "/"),
        "open_prs_verified": open_prs_verified,
        "conflicts": conflicts,
        "branches": branches,
        "dry_run_commands": commands,
        "mutations_executed": False,
    }


def _verify_base_and_collect_unmerged(
    refs: dict[str, dict[str, str]],
    *,
    cwd: Path,
    remote: str,
    base_ref: str,
    integration_branch: str,
    require_integration_merged: bool = False,
) -> set[str]:
    base_res = _run_git(["rev-parse", "--verify", f"{base_ref}^{{commit}}"], cwd=cwd, check=True)
    base_sha = base_res.stdout.strip()
    if require_integration_merged:
        integ_entry = refs.get(integration_branch)
        integ_sha = integ_entry.get("remote_sha") if integ_entry else None
        if not integ_sha:
            raise RuntimeError(
                f"Required integration branch {remote}/{integration_branch} is missing from {remote} refs"
            )
        if not is_ancestor(integ_sha, base_sha, cwd=cwd):
            raise RuntimeError(
                f"Integration branch {remote}/{integration_branch} is not merged into {base_ref}"
            )
    unmerged: set[str] = set()
    for name, entry in refs.items():
        captured_sha = entry.get("remote_sha") or entry.get("local_sha")
        if captured_sha and not is_ancestor(captured_sha, base_sha, cwd=cwd):
            unmerged.add(name)
    return unmerged


def execute_archive(
    report: dict,
    *,
    cwd: Path = ROOT,
    remote: str = "origin",
    delete_remote: bool = False,
    delete_allowlist: set[str] | None = None,
    tag_only: bool = False,
    batch_size: int = 20,
) -> dict:
    """Create annotated archive/* tags, push & verify them on remote, and optionally prune."""
    if batch_size < 1:
        raise ValueError("batch_size must be positive")
    if is_dirty_worktree(cwd):
        raise RuntimeError("Refusing --execute on a dirty working tree")
    if not report.get("open_prs_verified", False):
        raise RuntimeError("Refusing --execute without verified open PR protection list")
    if report.get("conflicts"):
        raise RuntimeError(f"Refusing --execute due to tag/DF conflicts: {report['conflicts']}")
    if delete_remote and not tag_only and not delete_allowlist:
        raise RuntimeError("--delete-remote requires a non-empty --delete-allowlist-file")

    existing_tags = read_archive_tags(cwd, remote=remote, check_remote=True)
    eligible_recs = [
        rec for rec in report["branches"]
        if rec.get("tag_sha") and not rec["protected"] and not rec["unmerged"] and not rec["diverged"]
    ]
    df_universe = set(existing_tags) | {rec["branch"] for rec in eligible_recs}

    tags_to_create: list[tuple[str, str]] = []
    tags_to_push: list[tuple[str, str]] = []
    branches_to_delete: list[tuple[str, str]] = []
    synced_count = 0

    for rec in eligible_recs:
        branch = rec["branch"]
        tag_sha = rec["tag_sha"]
        if _has_df_conflict(branch, df_universe):
            raise RuntimeError(f"Refusing --execute due to archive tag D/F conflict on {branch}")
        tag_name = f"archive/{branch}"
        existing = existing_tags.get(branch, {})
        local_existing = existing.get("local_sha")
        remote_existing = existing.get("remote_sha")
        if (local_existing and local_existing != tag_sha) or (remote_existing and remote_existing != tag_sha):
            raise RuntimeError(f"Tag conflict for {tag_name}: expected {tag_sha}, found {existing}")

        if remote_existing == tag_sha:
            # Remote tag already matches expected SHA; treat as synced without creating conflicting local tag objects.
            synced_count += 1
        else:
            if not local_existing:
                tags_to_create.append((tag_name, tag_sha))
            tags_to_push.append((tag_name, tag_sha))

        remote_sha = rec.get("remote_sha")
        if remote_sha and delete_remote and not tag_only and delete_allowlist and branch in delete_allowlist:
            branches_to_delete.append((branch, remote_sha))

    for tag_name, tag_sha in tags_to_create:
        _run_git(
            ["tag", "-a", "-m", f"Archive branch {tag_name[len('archive/'):]} ({tag_sha})", "--", tag_name, tag_sha],
            cwd=cwd,
            check=True,
        )

    for idx in range(0, len(tags_to_push), batch_size):
        chunk = tags_to_push[idx : idx + batch_size]
        refspecs = [f"refs/tags/{tag_name}:refs/tags/{tag_name}" for tag_name, _ in chunk]
        _run_git(["push", remote, "--", *refspecs], cwd=cwd, check=True)

    if tags_to_push:
        verified = read_archive_tags(cwd, remote=remote, check_remote=True)
        for tag_name, expected_sha in tags_to_push:
            short = tag_name[len("archive/") :]
            got = verified.get(short, {}).get("remote_sha")
            if got != expected_sha:
                raise RuntimeError(f"Remote tag verification failed for {tag_name}: got {got}, expected {expected_sha}")

    deleted_branches: list[str] = []
    if branches_to_delete:
        for idx in range(0, len(branches_to_delete), batch_size):
            chunk = branches_to_delete[idx : idx + batch_size]
            lease_flags = [f"--force-with-lease=refs/heads/{branch}:{sha}" for branch, sha in chunk]
            delete_specs = [f":refs/heads/{branch}" for branch, _ in chunk]
            _run_git(["push", remote, *lease_flags, "--", *delete_specs], cwd=cwd, check=True)
            deleted_branches.extend(branch for branch, _ in chunk)

    return {
        **report,
        "mutations_executed": True,
        "tags_pushed": [name for name, _ in tags_to_push],
        "tags_already_synced": synced_count,
        "deleted_remote_branches": deleted_branches,
    }


def _display(report: dict) -> str:
    lines = [
        f"Plan: {report['plan']}",
        f"Branches inspected: {len(report['branches'])}",
        f"Conflicts: {len(report.get('conflicts', []))}",
        "Dry-run commands:",
    ]
    lines.extend(f"  {command}" for command in report["dry_run_commands"])
    if not report["dry_run_commands"]:
        lines.append("  (none)")
    if report.get("mutations_executed"):
        lines.append(
            f"Executed: tags_pushed={len(report.get('tags_pushed', []))}, "
            f"already_synced={report.get('tags_already_synced', 0)}, "
            f"deleted_remote={len(report.get('deleted_remote_branches', []))}"
        )
    else:
        lines.append("No git mutations executed.")
    return "\n".join(lines)


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, default=DEFAULT_PLAN, help="archive plan Markdown file")
    parser.add_argument("--json", action="store_true", help="emit deterministic JSON")
    parser.add_argument("--repo", type=Path, default=ROOT, help="target git repository path")
    parser.add_argument("--remote", default="origin", help="remote name (default origin)")
    parser.add_argument("--base", default=None, help="integration base ref (defaults to refs/remotes/<remote>/master)")
    parser.add_argument(
        "--integration-branch",
        default="integration/monorepo-v2",
        help="integration branch required to be merged into --base before execution",
    )
    parser.add_argument("--open-prs-file", type=Path, default=None, help="JSON file of open PRs")
    parser.add_argument(
        "--allow-gh-unavailable",
        action="store_true",
        help="dry-run only: continue if open PR check fails",
    )
    parser.add_argument("--batch-size", type=int, default=20, help="remote push/delete batch size")
    parser.add_argument("--tag-only", action="store_true", help="create/push archive/* tags without deleting")
    parser.add_argument("--delete-remote", action="store_true", help="delete allowlisted remote branches after verifying tags")
    parser.add_argument("--delete-allowlist-file", type=Path, default=None, help="explicit list of branch names allowed for --delete-remote")
    parser.add_argument("--execute", action="store_true", help="mutate git tags/branches (requires guards)")
    parser.add_argument("--confirm-po-approval", action="store_true", help="confirm Product Owner approval")
    parser.add_argument("--confirm-ci-green", action="store_true", help="confirm CI checks passed")
    args = parser.parse_args(argv)

    repo_root = args.repo.resolve()
    plan_path = args.plan if args.plan.is_absolute() else repo_root / args.plan
    base_ref = args.base or f"refs/remotes/{args.remote}/master"
    try:
        delete_allowlist: set[str] | None = None
        if args.delete_allowlist_file is not None:
            delete_allowlist = read_delete_allowlist(args.delete_allowlist_file)
        if args.execute:
            if args.allow_gh_unavailable:
                raise RuntimeError("--allow-gh-unavailable is forbidden with --execute")
            if not (args.confirm_po_approval and args.confirm_ci_green):
                raise RuntimeError("--execute requires both --confirm-po-approval and --confirm-ci-green")
            if args.delete_remote and not args.tag_only and not delete_allowlist:
                raise RuntimeError("--delete-remote requires --delete-allowlist-file")
        text = plan_path.read_text(encoding="utf-8")
        refs = read_refs(repo_root, remote=args.remote)
        worktree_branches = read_worktree_branches(repo_root)
        open_pr_branches, prs_verified = read_open_pr_branches(
            args.open_prs_file,
            cwd=repo_root,
            remote=args.remote,
            allow_unavailable=(args.allow_gh_unavailable or not args.execute),
        )
        unmerged = _verify_base_and_collect_unmerged(
            refs,
            cwd=repo_root,
            remote=args.remote,
            base_ref=base_ref,
            integration_branch=args.integration_branch,
            require_integration_merged=args.execute,
        )
        existing_tags = read_archive_tags(repo_root, remote=args.remote, check_remote=args.execute)
        report = build_report(
            args.plan,
            text,
            refs,
            extra_protected=worktree_branches | open_pr_branches,
            unmerged_branches=unmerged,
            existing_tags=existing_tags,
            open_prs_verified=prs_verified,
        )
        if args.execute:
            report = execute_archive(
                report,
                cwd=repo_root,
                remote=args.remote,
                delete_remote=args.delete_remote,
                delete_allowlist=delete_allowlist,
                tag_only=args.tag_only,
                batch_size=args.batch_size,
            )
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(report, sort_keys=True, indent=2))
    else:
        print(_display(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
