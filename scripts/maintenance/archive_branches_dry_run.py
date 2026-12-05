"""Read-only inventory and dry-run tag plan for the branch archive proposal."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Iterable


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PLAN = Path("docs/branch-archive-plan.md")
REF_FORMAT = "%(refname)%09%(objectname)"
PROTECTED_SECTION = re.compile(
    r"Protected\s*/\s*Active.*?(?=\n\s*(?:[-*+]\s+\*\*Superseded\b|## )|\Z)",
    re.IGNORECASE | re.DOTALL,
)
CODE_SPAN = re.compile(r"`([^`]+)`")


def _branch_name(value: str) -> str | None:
    """Normalize a branch/ref token; ignore tags, paths, and revision syntax."""
    value = value.strip().strip(".,;:()[]{}")
    if value.startswith("origin/"):
        value = value[len("origin/") :]
    if value.startswith(("refs/", "archive/")) or ".." in value or " " in value:
        return None
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]*", value):
        return None
    if value.endswith("/") or "//" in value or value.endswith(".lock"):
        return None
    return value


def parse_plan(text: str) -> tuple[set[str], set[str]]:
    """Return explicitly named branches and branches marked protected in the plan."""
    names: set[str] = set()
    for token in CODE_SPAN.findall(text):
        name = _branch_name(token)
        if name:
            names.add(name)

    # Markdown tables commonly identify branches by a Branch/Name/Ref column.
    for line in text.splitlines():
        if "|" not in line or re.search(r"^\s*\|?\s*:?-{2,}", line):
            continue
        cells = [cell.strip().strip("`") for cell in line.strip().strip("|").split("|")]
        if cells and cells[0].lower() in {"branch", "name", "ref", "branch name"}:
            continue
        for cell in cells:
            name = _branch_name(cell.strip("`"))
            if name:
                names.add(name)

    match = PROTECTED_SECTION.search(text)
    protected = set()
    if match:
        for token in CODE_SPAN.findall(match.group(0)):
            name = _branch_name(token)
            if name:
                protected.add(name)
    return names, protected


def read_refs(cwd: Path = ROOT) -> dict[str, dict[str, str]]:
    """Read local and origin refs with git; this command does not mutate the repo."""
    result = subprocess.run(
        ["git", "for-each-ref", f"--format={REF_FORMAT}", "refs/remotes/origin", "refs/heads"],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=True,
    )
    refs: dict[str, dict[str, str]] = {}
    for line in result.stdout.splitlines():
        if "\t" not in line:
            continue
        ref, sha = line.split("\t", 1)
        if ref == "origin/HEAD" or ref.endswith("/HEAD"):
            continue
        remote_prefix = "refs/remotes/origin/"
        local_prefix = "refs/heads/"
        if ref.startswith(remote_prefix):
            remote = True
            branch = ref[len(remote_prefix) :]
        elif ref.startswith(local_prefix):
            remote = False
            branch = ref[len(local_prefix) :]
        else:
            continue
        entry = refs.setdefault(branch, {})
        entry["remote_sha" if remote else "local_sha"] = sha
    return refs


def build_report(plan_path: Path, text: str, refs: dict[str, dict[str, str]]) -> dict:
    planned, protected = parse_plan(text)
    branches = []
    commands = []
    for name in sorted(refs):
        entry = refs[name]
        sha = entry.get("remote_sha") or entry.get("local_sha")
        eligible = name not in protected
        record = {
            "branch": name,
            "local_sha": entry.get("local_sha"),
            "remote_sha": entry.get("remote_sha"),
            "protected": name in protected,
            "in_plan": name in planned,
            "tag_sha": sha if eligible else None,
        }
        branches.append(record)
        if eligible and sha:
            commands.append(f"git tag archive/{name} {sha}")
    return {
        "plan": str(plan_path),
        "branches": branches,
        "dry_run_commands": commands,
        "mutations_executed": False,
    }


def _display(report: dict) -> str:
    lines = [f"Plan: {report['plan']}", f"Branches inspected: {len(report['branches'])}", "Dry-run commands:"]
    lines.extend(f"  {command}" for command in report["dry_run_commands"])
    if not report["dry_run_commands"]:
        lines.append("  (none)")
    lines.append("No git mutations executed.")
    return "\n".join(lines)


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, default=DEFAULT_PLAN, help="archive plan Markdown file")
    parser.add_argument("--json", action="store_true", help="emit deterministic JSON")
    args = parser.parse_args(argv)
    plan_path = args.plan if args.plan.is_absolute() else ROOT / args.plan
    try:
        text = plan_path.read_text(encoding="utf-8")
        refs = read_refs(ROOT)
    except (OSError, subprocess.CalledProcessError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    report = build_report(args.plan, text, refs)
    if args.json:
        print(json.dumps(report, sort_keys=True, indent=2))
    else:
        print(_display(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
