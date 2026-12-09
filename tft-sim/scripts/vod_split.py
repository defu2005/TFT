"""Audit the public VOD split ledger and optional proposed metadata. No media I/O."""

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LEDGER = ROOT / "manifests/evidence/m1-split-policy.json"
SPLITS = {"train", "development", "holdout", "quarantine"}
SHA256 = re.compile(r"[a-f0-9]{64}")
UNKNOWN = {"unknown", "unverified", "unset", "n/a", "none", "null", "tbd"}


def identifier(value):
    if not isinstance(value, str):
        return None
    value = value.strip()
    return value if value and value.casefold() not in UNKNOWN else None


def audit(records):
    """A source identity conservatively covers every clip derived from that source."""
    owner = {}
    patches = defaultdict(set)
    exposed = set()
    held = set()
    counts = Counter()
    ids = set()
    errors = []
    aliases = {}
    for row in records:
        if not isinstance(row, dict):
            raise ValueError("each record must be an object")
        alias = identifier(row.get("original_match_alias"))
        canonical = identifier(row.get("match_id"))
        if alias and canonical and aliases.setdefault(alias, canonical) != canonical:
            errors.append(f"{alias}: conflicting match aliases")
    for row in records:
        if not isinstance(row, dict):
            raise ValueError("each record must be an object")
        name = identifier(row.get("record_id"))
        if not name or name in ids:
            errors.append(f"missing or duplicate record_id: {name}")
        ids.add(name)
        split = row.get("split")
        if split not in SPLITS:
            errors.append(f"{name}: invalid split")
            continue
        counts[split] += 1
        match = identifier(row.get("match_id"))
        match = aliases.get(match, match)
        source = identifier(row.get("source_id"))
        hotfix = identifier(row.get("hotfix_id"))
        seen = row.get("exposed")
        if any(v is None for v in (match, source, hotfix)) or type(seen) is not bool:
            if split != "quarantine":
                errors.append(f"{name}: unknown provenance requires quarantine")
        identities = set()
        for kind, value in (("match", match), ("source", source)):
            if value:
                identities.add((kind, value))
        digests = row.get("frame_sha256", [])
        if not isinstance(digests, list):
            raise ValueError(f"{name}: frame_sha256 must be a list")
        for digest in [row.get("artifact_sha256"), *digests]:
            if not isinstance(digest, str) or not SHA256.fullmatch(digest):
                errors.append(f"{name}: invalid or missing SHA-256")
            else:
                identities.add(("sha256", digest))
        if match and hotfix:
            patches[match].add(hotfix)
        if seen is True:
            exposed.update(identities)
        if split == "holdout":
            held.update(identities)
        for identity in identities:
            previous = owner.setdefault(identity, split)
            if previous != split:
                errors.append(f"{name}: shared {identity[0]} crosses {previous}/{split}")
    for match, versions in patches.items():
        if len(versions) > 1:
            errors.append(f"{match}: conflicting hotfix assignments")
    for kind, value in sorted(exposed & held):
        errors.append(f"holdout reuses exposed {kind}: {value}")
    return {"records": len(records), "splits": dict(counts), "errors": sorted(set(errors))}


def read_manifest(path):
    for candidate in (path, path.resolve()):
        if re.search(r"holdout[\W_]*sealed", str(candidate), re.I):
            raise ValueError("sealed paths are outside the metadata audit")
    if path.suffix.lower() != ".json":
        raise ValueError("expected a JSON metadata manifest")
    with path.open(encoding="utf-8-sig") as stream:
        rows = json.load(stream)["records"]
    if not isinstance(rows, list):
        raise ValueError("records must be a list")
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", nargs="?", type=Path,
                        help="public JSON metadata with additional proposed records")
    args = parser.parse_args()
    try:
        records = read_manifest(LEDGER)
        if args.candidate:
            records.extend(read_manifest(args.candidate))
        report = audit(records)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print(f"Invalid manifest: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2))
    return int(bool(report["errors"]))


if __name__ == "__main__":
    sys.exit(main())
