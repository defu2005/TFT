"""Read-only pull request inventory. Compare each PR's own delta against a pinned master."""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import subprocess
import sys


def git(*args):
    return subprocess.check_output(["git", *args])


def commit(oid):
    if not isinstance(oid, str) or not re.fullmatch("[0-9a-f]{40}", oid):
        raise ValueError("expected a full Git object ID")
    return oid


def tree(sha):
    result = {}
    for entry in git("ls-tree", "-rz", commit(sha)).split(b"\0"):
        if entry:
            meta, name = entry.split(b"\t", 1)
            result[name.decode("utf-8")] = meta.decode("ascii")
    return result


def compare(pr, master, target, children):
    base = commit(pr["baseRefOid"])
    head = commit(pr["headRefOid"])
    bases = git("merge-base", "--all", base, head).decode().splitlines()
    if len(bases) != 1:
        raise ValueError("ambiguous common ancestor")
    ancestor = commit(bases[0])
    # Split renames into two paths. Removals and mode changes require manual review.
    names = git("diff", "--no-ext-diff", "--no-textconv", "--name-only",
                "-z", "--no-renames", ancestor, head).split(b"\0")
    source = tree(head)
    paths = {}
    for raw in names:
        if not raw:
            continue
        name = raw.decode("utf-8")
        src, dst = source.get(name), master.get(name)
        if src is None:
            state = "removed"
        elif not src.startswith(("100644 blob ", "100755 blob ")):
            state = "special"
        elif src == dst:
            state = "identical"
        elif dst is None:
            state = "absent"
        elif src.split()[-1] == dst.split()[-1]:
            state = "mode"
        else:
            state = "different"
        paths[name] = dict(status=state, head=src, master=dst)

    counts = Counter(item["status"] for item in paths.values())
    number = pr["number"]
    reasons = []
    if not paths or len(paths) != pr["changedFiles"]:
        reasons.append("check_changed_files")
    if counts["identical"] != len(paths):
        reasons.append("inspect_delta")
    if pr.get("isCrossRepository") is not False:
        reasons.append("external_or_unknown")
    if pr["mergeable"] != "MERGEABLE":
        reasons.append("check_mergeability")
    if pr["isDraft"] is not True:
        reasons.append("in_review")
    deps = [p for p in children.get(pr["headRefName"], []) if p["number"] != number]
    if any(p["baseRefOid"] != head for p in deps):
        reasons.append("base_changed")
    return dict(number=number, master=target, base=base, head=head, merge_base=ancestor,
                base_ref=pr["baseRefName"], head_ref=pr["headRefName"],
                draft=pr["isDraft"], mergeable=pr["mergeable"],
                dependent_prs=sorted(p["number"] for p in deps), counts=dict(counts),
                manual_reasons=reasons, paths=paths)


def audit(snapshot, target):
    master = tree(target)
    children = {}
    numbers = set()
    for pr in snapshot:
        n = pr["number"]
        if type(n) is not int or n < 1 or n in numbers:
            raise ValueError("missing or duplicate PR number")
        numbers.add(n)
        children.setdefault(pr["baseRefName"], []).append(pr)
    with ThreadPoolExecutor(max_workers=4) as pool:
        reports = list(pool.map(lambda p: compare(p, master, target, children), snapshot))
    reports.sort(key=lambda r: r["number"])
    return {"master": target, "count": len(reports),
            "exact_candidates": [r["number"] for r in reports if not r["manual_reasons"]],
            "prs": reports}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path, help="JSON array from gh pr list")
    parser.add_argument("--master", required=True, help="pinned master SHA")
    parser.add_argument("--output", type=Path, required=True, help="new report outside Git")
    args = parser.parse_args()
    snapshot = json.loads(args.snapshot.read_text(encoding="utf-8-sig"))
    report = audit(snapshot, args.master)
    with args.output.open("x", encoding="utf-8", newline="\n") as out:
        json.dump(report, out, sort_keys=True, indent=2, ensure_ascii=True)
        out.write("\n")
    print(f"{report['count']} PRs. Review exact candidates {report['exact_candidates']}. "
          "No GitHub changes.", file=sys.stderr)


if __name__ == "__main__":
    main()
