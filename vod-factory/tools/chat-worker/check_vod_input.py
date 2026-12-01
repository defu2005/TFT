"""Check documented TFT VOD input rules, optionally using the official JSON Schema."""
import argparse
import hashlib
import json
from pathlib import Path
import re


def require(condition, path, reason):
    if not condition:
        raise ValueError(f"{path}: {reason}")


def index_rows(rows, path):
    indexed = {}
    for row in rows:
        key = row.get("id")
        require(isinstance(key, str) and key and key not in indexed, path, f"ID trống hoặc trùng: {key!r}")
        indexed[key] = row
    return indexed


def check_record(record, manifest=None):
    require(record.get("schema_version") == "tft.vod.input.v1", "schema_version", "sai phiên bản")
    for key in ("data_kind", "source", "producer", "match", "snapshots", "events", "evidence"):
        require(key in record, key, "thiếu trường gốc")
    source = record["source"]
    frame_count = source["frame_count"]
    start = source["core"]["start_frame"]
    end = source["core"]["end_frame_exclusive"]
    require(type(frame_count) is int and type(start) is int and type(end) is int and
            0 <= start < end <= frame_count, "source.core", "khoảng frame core không hợp lệ")
    ticks = None
    if manifest is not None:
        ticks = manifest["source_pts_ticks"]
        keys = {"media_sha256": "media_sha256", "width": "width", "height": "height",
                "time_base": "source_time_base"}
        for key, manifest_key in keys.items():
            require(source[key] == manifest[manifest_key], f"source.{key}", "khác manifest")
        require(len(ticks) == frame_count and source["first_pts"] == ticks[0],
                "source", "số frame hoặc first_pts khác manifest")

    def point(at, path, core=False):
        frame, pts = at["frame"], at["pts"]
        lo, hi = (start, end) if core else (0, frame_count)
        require(type(frame) is int and lo <= frame < hi and type(pts) is int, path, "frame/PTS ngoài phạm vi")
        if ticks is not None:
            require(ticks[frame] == pts, path, "PTS không khớp manifest")
        return frame, pts

    evidence = index_rows(record["evidence"], "evidence")
    snapshots = index_rows(record["snapshots"], "snapshots")
    events = index_rows(record["events"], "events")
    for key, row in evidence.items():
        if row.get("at") is not None:
            point(row["at"], f"evidence.{key}.at")

    def walk(node, path):
        if isinstance(node, list):
            for i, value in enumerate(node):
                walk(value, f"{path}[{i}]")
        if not isinstance(node, dict):
            return
        if "evidence_ids" in node:
            ids = node["evidence_ids"]
            require(isinstance(ids, list) and all(isinstance(k, str) and k in evidence for k in ids),
                    path, "tham chiếu evidence không phân giải được")
        if "status" in node and "value" in node:
            status, value = node["status"], node["value"]
            if status in ("observed", "inferred"):
                require(value is not None and node.get("evidence_ids"), path, f"{status} cần giá trị và bằng chứng")
            else:
                require(status in ("obscured", "ambiguous", "untested", "not_applicable", "conflict") and
                        value is None and isinstance(node.get("reason"), str) and node["reason"].strip(),
                        path, "trạng thái chưa biết cần value=null và lý do")
        for key, value in node.items():
            walk(value, f"{path}.{key}")

    walk(record, "$")
    for key, row in snapshots.items():
        path = f"snapshots.{key}"
        point(row["at"], f"{path}.at", core=True)
        for field in ("view", "stage", "round", "phase", "timer_s", "self", "opponent_board"):
            require(field in row, path, f"thiếu {field}")
        for field in ("gold", "hp", "level", "xp", "shop", "board", "bench", "traits", "augments"):
            require(field in row["self"], f"{path}.self", f"thiếu {field}")
        shop = row["self"]["shop"]
        require(isinstance(shop, list) and len(shop) == 5, f"{path}.self.shop", "cần đúng 5 ô")
    for key, event in events.items():
        path = f"events.{key}"
        for label in ("before_snapshot_id", "after_snapshot_id"):
            require(event[label] is None or event[label] in snapshots, path, f"{label} không phân giải được")
        timing = event["timing"]
        if timing["kind"] == "first_visible":
            first = point(timing["at"], f"{path}.timing.at", core=True)
            if timing.get("settled_at") is not None:
                settled = point(timing["settled_at"], f"{path}.timing.settled_at")
                require(settled[0] >= first[0] and settled[1] >= first[1], path, "settled_at trước onset")
        elif timing["kind"] == "bounded":
            lower = point(timing["from"], f"{path}.timing.from", core=True)
            upper = point(timing["through"], f"{path}.timing.through", core=True)
            require(lower[0] <= upper[0] and lower[1] <= upper[1], path, "khoảng event ngược thứ tự")
        else:
            require(False, path, "timing.kind chưa được mô tả trong hợp đồng đính kèm")


def file_hash(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", type=Path)
    parser.add_argument("--schema", type=Path, help="JSON Schema chính thức khi có")
    parser.add_argument("--manifest", type=Path, help="Manifest source_pts_ticks từ cutter")
    parser.add_argument("--media", type=Path, help="MP4 dùng để kiểm SHA-256")
    parser.add_argument("--evidence-root", type=Path, help="Thư mục chứa ảnh để kiểm SHA-256")
    args = parser.parse_args()
    try:
        record = json.loads(args.record.read_text(encoding="utf-8"))
        manifest = json.loads(args.manifest.read_text(encoding="utf-8")) if args.manifest else None
        check_record(record, manifest)
        if args.schema:
            from jsonschema import Draft202012Validator
            schema = json.loads(args.schema.read_text(encoding="utf-8"))
            Draft202012Validator.check_schema(schema)
            error = next(Draft202012Validator(schema).iter_errors(record), None)
            require(error is None, "JSON Schema chính thức", error.message if error else "")
        if args.media:
            require(file_hash(args.media) == record["source"]["media_sha256"], "source.media_sha256", "khác byte MP4")
        if args.evidence_root:
            root = args.evidence_root.resolve()
            for row in record["evidence"]:
                if row.get("kind") not in ("frame", "crop"):
                    continue
                name = row["asset"]
                path = (root / name).resolve()
                require(not Path(name).is_absolute() and path.is_relative_to(root), "evidence.asset", "đường dẫn thoát thư mục")
                digest = row["sha256"]
                require(isinstance(digest, str) and re.fullmatch(r"[a-f0-9]{64}", digest)
                        and file_hash(path) == digest, f"evidence.{row['id']}.sha256", "khác byte ảnh")
        print("PASS: kiểm theo hợp đồng Markdown" + (" và JSON Schema chính thức" if args.schema else " (chưa kiểm JSON Schema chính thức)"))
    except (ValueError, KeyError, TypeError, OSError, ImportError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
