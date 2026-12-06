#!/usr/bin/env python3
"""Drive Evidence Manifest CLI for TFT Coach (Wave 5A).

Manages SHA-256 + Google Drive ID manifests under manifests/evidence/ so raw VODs,
snapshots, crops, and checkpoints stay on 5 TB Google Drive instead of Git.
Pure Python 3 standard library only.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import time
from typing import Any

import patch_registry

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
DEFAULT_FOLDERS_CONFIG = REPO_ROOT / "contracts" / "evidence-drive-folders.json"
DEFAULT_MANIFEST_DIR = REPO_ROOT / "manifests" / "evidence"

VALID_SPLITS = ("calibration", "holdout-sealed", "vods", "ocr-crops", "labels", "checkpoints")
VALID_EVIDENCE_KINDS = ("real", "synthetic")
REQUIRED_ENTRY_FIELDS = (
    "sha256",
    "split",
    "patch",
    "source",
    "drive_file_id",
    "evidence_kind",
    "file_name",
    "size_bytes",
    "recorded_at",
)
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
FOLDER_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
VALID_DRIVE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{15,}$")
CMD_META_RE = re.compile(r'[&|<>^%"!\r\n]')
DRIVE_ID_RE = re.compile(r'(?:"id"\s*:\s*"|\b(?:ID:\s*|id=))([A-Za-z0-9_-]{15,})')


def compute_sha256(file_path: pathlib.Path) -> str:
    """Compute lowercase SHA-256 hex digest using streamed reads."""
    digest = hashlib.sha256()
    with file_path.open("rb") as fh:
        while chunk := fh.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def load_folder_config(config_path: pathlib.Path) -> dict[str, Any]:
    """Load Drive folder registry JSON."""
    if not config_path.exists():
        raise FileNotFoundError(
            f"Folder config not found at {config_path}. Run 'init-config' first."
        )
    return json.loads(config_path.read_text(encoding="utf-8"))


UPLOAD_TRANSIENT_RE = re.compile(
    r"\b(?:429|rateLimitExceeded|RATE_LIMIT_EXCEEDED|userRateLimitExceeded|backendError)\b",
    re.IGNORECASE,
)
_UPLOAD_BACKOFFS = (5.0, 65.0)


def upload_to_drive(local_file: pathlib.Path, folder_id: str) -> str:
    """Upload local_file into folder_id via bare `gdrive` CLI and return its file ID."""
    folder_id = str(folder_id).strip()
    if not FOLDER_ID_RE.match(folder_id):
        raise ValueError(f"Invalid Drive folder ID: {folder_id!r}")
    gdrive_bin = shutil.which("gdrive") or "gdrive"
    args = ["mutate", "upload", str(local_file), "--parent", folder_id, "--json"]
    if os.name == "nt" and pathlib.Path(gdrive_bin).suffix.lower() in (".cmd", ".bat"):
        if CMD_META_RE.search(gdrive_bin) or CMD_META_RE.search(str(local_file)):
            raise ValueError("Unsafe characters rejected in Windows gdrive command arguments")
        cmd = [os.environ.get("COMSPEC") or "cmd.exe", "/d", "/c", gdrive_bin, *args]
    else:
        cmd = [gdrive_bin, *args]
    proc = None
    for attempt in range(len(_UPLOAD_BACKOFFS) + 1):
        proc = subprocess.run(cmd, text=True, capture_output=True, encoding="utf-8", errors="replace")
        if proc.returncode == 0:
            break
        err_text = (proc.stdout + proc.stderr).strip()
        if attempt < len(_UPLOAD_BACKOFFS) and UPLOAD_TRANSIENT_RE.search(err_text):
            time.sleep(_UPLOAD_BACKOFFS[attempt])
            continue
        raise RuntimeError(f"gdrive upload failed (exit {proc.returncode}): {err_text}")
    assert proc is not None
    stdout_text = proc.stdout.strip()
    if stdout_text:
        for line in reversed(stdout_text.splitlines()):
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(payload, dict) and isinstance(payload.get("id"), str):
                candidate = payload["id"].strip()
                if VALID_DRIVE_ID_RE.match(candidate):
                    return candidate
        try:
            payload = json.loads(stdout_text)
        except json.JSONDecodeError:
            payload = None
        if isinstance(payload, dict) and isinstance(payload.get("id"), str):
            candidate = payload["id"].strip()
            if VALID_DRIVE_ID_RE.match(candidate):
                return candidate
    combined = proc.stdout + "\n" + proc.stderr
    matches = DRIVE_ID_RE.findall(combined)
    if not matches or not VALID_DRIVE_ID_RE.match(matches[-1]):
        raise RuntimeError(f"Upload succeeded but could not parse Drive file ID from: {combined.strip()}")
    return matches[-1]


def validate_manifest_doc(doc: dict[str, Any], *, registry_path=patch_registry.DEFAULT_REGISTRY) -> list[str]:
    """Validate a manifest document; return a list of human-readable error strings."""
    errors: list[str] = []
    if not isinstance(doc, dict):
        return ["Manifest root must be a JSON object."]

    entries = doc.get("entries")
    if not isinstance(entries, list):
        return ["Manifest must contain an 'entries' list."]

    declared_split = doc.get("split")
    v2 = doc.get("schema") == "tft.evidence.manifest.v2"
    registry = None
    entries_for_split = entries if isinstance(entries, list) else []
    has_holdout = declared_split == "holdout-sealed" or any(
        isinstance(row, dict) and row.get("split") == "holdout-sealed" for row in entries_for_split
    )
    if v2 and has_holdout:
        try:
            registry = patch_registry.load_patch_registry(registry_path)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            errors.append(f"invalid patch registry: {exc}")
    seen_kinds: set[str] = set()
    seen_hashes: set[str] = set()

    for idx, entry in enumerate(entries):
        prefix = f"entries[{idx}]"
        if not isinstance(entry, dict):
            errors.append(f"{prefix}: must be a JSON object")
            continue

        for field in REQUIRED_ENTRY_FIELDS:
            val = entry.get(field)
            if field == "patch" and val is None and doc.get("schema") == "tft.evidence.manifest.v2" and entry.get("patch_status") in {"ambiguous", "unresolved", "conflict", "rejected_mode"}:
                continue
            if val is None or (isinstance(val, str) and not val.strip()):
                errors.append(f"{prefix}: missing required field '{field}'")

        sha = str(entry.get("sha256", "")).strip().lower()
        if sha and not SHA256_RE.match(sha):
            errors.append(f"{prefix}: invalid sha256 '{sha}'")
        elif sha in seen_hashes:
            errors.append(f"{prefix}: duplicate sha256 '{sha}'")
        elif sha:
            seen_hashes.add(sha)

        split = entry.get("split")
        if split not in VALID_SPLITS:
            errors.append(f"{prefix}: invalid split '{split}' (expected one of {VALID_SPLITS})")
        elif declared_split and split != declared_split:
            errors.append(f"{prefix}: split '{split}' does not match manifest split '{declared_split}'")

        kind = entry.get("evidence_kind")
        if kind not in VALID_EVIDENCE_KINDS:
            errors.append(f"{prefix}: invalid evidence_kind '{kind}' (expected 'real' or 'synthetic')")
        else:
            seen_kinds.add(kind)
            if split == "holdout-sealed" and kind != "real":
                errors.append(f"{prefix}: holdout-sealed only allows evidence_kind='real'")
        if v2 and split == "holdout-sealed":
            status = entry.get("patch_status")
            if status not in {"resolved", "pinned"}:
                errors.append(f"{prefix}: holdout-sealed requires patch_status='resolved' or 'pinned'")
            if not isinstance(entry.get("patch_id"), str) or not entry["patch_id"].strip():
                errors.append(f"{prefix}: holdout-sealed requires non-empty patch_id")
            ruleset_id = entry.get("ruleset_id")
            if not isinstance(ruleset_id, str) or not ruleset_id.strip():
                errors.append(f"{prefix}: holdout-sealed requires non-empty ruleset_id")
            elif registry is not None and not any(
                (patch.get("ruleset_ref") or {}).get("ruleset_id") == ruleset_id
                and patch.get("patch_id") == entry.get("patch_id")
                and patch.get("set_id") == entry.get("set_id")
                for patch in registry.get("patches", [])
            ):
                errors.append(f"{prefix}: unregistered ruleset_id/patch_id/set_id combination")

    if len(seen_kinds) > 1:
        errors.append(f"Manifest mixes evidence_kind values {sorted(seen_kinds)}; synthetic and real must stay strictly separate.")

    return errors


def cmd_init_config(args: argparse.Namespace) -> int:
    """Create or update contracts/evidence-drive-folders.json."""
    config_path = pathlib.Path(args.config)
    existing = json.loads(config_path.read_text(encoding="utf-8")) if config_path.exists() else {}
    folders = dict(existing.get("folders", {}))
    folders["root"] = args.root_id
    for key, val in (
        ("vods", args.vods_id),
        ("holdout-sealed", args.holdout_id),
        ("ocr-crops", args.ocr_crops_id),
        ("labels", args.labels_id),
        ("manifests", args.manifests_id),
        ("checkpoints", args.checkpoints_id),
    ):
        if val:
            folders[key] = val

    payload = {
        "schema": "tft.evidence.drive-folders.v1",
        "drive_root_name": "TFT-Evidence",
        "folders": folders,
        "split_to_folder": existing.get(
            "split_to_folder",
            {
                "vods": "vods",
                "calibration": "vods",
                "holdout-sealed": "holdout-sealed",
                "ocr-crops": "ocr-crops",
                "labels": "labels",
                "checkpoints": "checkpoints",
            },
        ),
    }
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote Drive folder config to {config_path}")
    return 0


def cmd_record(args: argparse.Namespace) -> int:
    """Hash a local evidence file, optionally upload to Drive, and update its split manifest."""
    local_file = pathlib.Path(args.local_file).resolve()
    if not local_file.is_file():
        raise FileNotFoundError(f"Evidence file not found: {local_file}")

    if args.split == "holdout-sealed" and args.evidence_kind != "real":
        raise ValueError("Policy violation: 'holdout-sealed' strictly rejects non-real evidence.")

    drive_id = (args.drive_id or "").strip()
    upload_folder_id = None
    if args.upload:
        cfg = load_folder_config(pathlib.Path(args.config))
        folder_key = cfg.get("split_to_folder", {}).get(args.split, args.split)
        upload_folder_id = cfg.get("folders", {}).get(folder_key)
        if not upload_folder_id:
            raise ValueError(f"No Drive folder ID configured for split '{args.split}' (folder '{folder_key}').")
    if not drive_id and not args.upload:
        raise ValueError("Provide --drive-id <id> or pass --upload to upload via gdrive first.")

    manifest_path = pathlib.Path(args.manifest_dir) / f"{args.split}.manifest.json"
    if manifest_path.exists():
        doc = json.loads(manifest_path.read_text(encoding="utf-8"))
    else:
        doc = {
            "schema": "tft.evidence.manifest.v1",
            "split": args.split,
            "evidence_kind": args.evidence_kind,
            "entries": [],
        }

    existing_kind = doc.get("evidence_kind")
    if existing_kind and existing_kind != args.evidence_kind:
        raise ValueError(
            f"Cannot mix evidence_kind='{args.evidence_kind}' into manifest locked to '{existing_kind}'."
        )

    sha256 = compute_sha256(local_file)
    entry = {
        "file_name": local_file.name,
        "sha256": sha256,
        "size_bytes": local_file.stat().st_size,
        "split": args.split,
        "evidence_kind": args.evidence_kind,
        "patch": args.patch,
        "source": args.source,
        "drive_file_id": drive_id or "PreflightDriveFileId000000000000",
        "recorded_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    tags = any(getattr(args, key, None) is not None for key in ("ruleset_id", "set_id", "patch_status", "patch_id"))
    if tags:
        entry.update({key: getattr(args, key) for key in ("ruleset_id", "set_id", "patch_status") if getattr(args, key, None) is not None})
        entry["patch_id"] = getattr(args, "patch_id", None) or args.patch
        entry["legacy_patch_hint"] = args.patch

    entries = [e for e in doc.get("entries", []) if e.get("sha256") != sha256]
    entries.append(entry)
    entries.sort(key=lambda e: (str(e.get("patch") or ""), str(e.get("file_name") or ""), str(e.get("sha256") or "")))
    doc["entries"] = entries
    if tags or doc.get("schema") == "tft.evidence.manifest.v2":
        doc["schema"] = "tft.evidence.manifest.v2"

    errors = validate_manifest_doc(doc, registry_path=getattr(args, "patch_registry", patch_registry.DEFAULT_REGISTRY))
    if errors:
        raise ValueError("Manifest validation failed:\n- " + "\n- ".join(errors))

    if args.upload:
        drive_id = upload_to_drive(local_file, upload_folder_id)
        entry["drive_file_id"] = drive_id

    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    print(f"Recorded {local_file.name} (sha256={sha256[:12]}..., drive_id={drive_id}) -> {manifest_path}")
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    """Validate an evidence manifest JSON file against Wave 5 invariants."""
    manifest_path = pathlib.Path(args.manifest_path)
    if not manifest_path.is_file():
        print(f"Manifest not found: {manifest_path}", file=sys.stderr)
        return 1
    doc = json.loads(manifest_path.read_text(encoding="utf-8"))
    errors = validate_manifest_doc(
        doc, registry_path=getattr(args, "patch_registry", patch_registry.DEFAULT_REGISTRY)
    )
    if errors:
        print(f"INVALID manifest ({manifest_path}):", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1
    print(f"OK: {manifest_path} ({len(doc['entries'])} entries verified)")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="TFT-Evidence Drive Manifest CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init-config", help="Initialize Drive folder ID registry")
    p_init.add_argument("--root-id", required=True, help="Google Drive folder ID for TFT-Evidence")
    p_init.add_argument("--vods-id", default=None)
    p_init.add_argument("--holdout-id", default=None)
    p_init.add_argument("--ocr-crops-id", default=None)
    p_init.add_argument("--labels-id", default=None)
    p_init.add_argument("--manifests-id", default=None)
    p_init.add_argument("--checkpoints-id", default=None)
    p_init.add_argument("--config", default=str(DEFAULT_FOLDERS_CONFIG))
    p_init.set_defaults(func=cmd_init_config)

    p_rec = sub.add_parser("record", help="Record an evidence artifact into a split manifest")
    p_rec.add_argument("local_file", help="Path to local evidence file")
    p_rec.add_argument("--split", required=True, choices=VALID_SPLITS)
    p_rec.add_argument("--patch", required=True, help="Verified TFT patch (e.g. 19.x)")
    p_rec.add_argument("--source", required=True, help="Authorized URL or provenance description")
    p_rec.add_argument("--drive-id", default=None, help="Existing Google Drive file ID")
    p_rec.add_argument("--upload", action="store_true", help="Upload to Drive via bare gdrive CLI")
    p_rec.add_argument("--evidence-kind", default="real", choices=VALID_EVIDENCE_KINDS)
    p_rec.add_argument("--config", default=str(DEFAULT_FOLDERS_CONFIG))
    p_rec.add_argument("--manifest-dir", default=str(DEFAULT_MANIFEST_DIR))
    p_rec.add_argument("--patch-registry", default=str(patch_registry.DEFAULT_REGISTRY))
    p_rec.add_argument("--ruleset-id")
    p_rec.add_argument("--set-id")
    p_rec.add_argument("--patch-id")
    p_rec.add_argument("--patch-status", choices=("resolved", "pinned", "ambiguous", "unresolved", "conflict", "rejected_mode"))
    p_rec.set_defaults(func=cmd_record)

    p_ver = sub.add_parser("verify", help="Verify manifest schema and evidence invariants")
    p_ver.add_argument("manifest_path", help="Path to manifest JSON file")
    p_ver.add_argument("--patch-registry", default=str(patch_registry.DEFAULT_REGISTRY))
    p_ver.set_defaults(func=cmd_verify)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
