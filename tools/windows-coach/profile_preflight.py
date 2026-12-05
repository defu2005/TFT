"""Validate approved profile bytes with the pinned producer, without capture."""
import json
from pathlib import Path
import runpy
import sys
from tempfile import TemporaryDirectory


def preflight(producer_root, config):
    scripts = producer_root / "scripts"
    sys.path.insert(0, str(scripts))
    # Load the producer's constructors and pinned-file reader. Its main runs
    # only under __main__, so no HWND, process, capture or OCR is started here.
    producer = runpy.run_path(str(scripts / "capture-set19-buy-smoke.py"))
    approval = config["profileApproval"]
    for kind, label in (("hud", "HUD"), ("context", "Context")):
        try:
            entry = approval[kind]
            path = Path(entry["path"])
            data = producer["pinned_file"](path.parent, entry)
            if kind == "hud":
                with TemporaryDirectory(prefix="tft-coach-hud-") as scratch:
                    snapshot = Path(scratch) / "hud.json"
                    snapshot.write_bytes(data)
                    reader = producer["Set19HudReader"](snapshot)
                    reader.close()
            else:
                profile = json.loads(data)
                if not isinstance(profile, dict) or not set(producer["NEGATIVE"]) <= profile.keys():
                    raise ValueError("thiếu nhóm âm bắt buộc hoặc JSON không phải object")
                producer["ReplayContext"](profile, approval["layout"]["clientSizePx"])
        except (OSError, ValueError, AttributeError, KeyError, TypeError, IndexError) as error:
            detail = " ".join(str(error).split())[:200]
            raise ValueError(f"Profile {label} lỗi. Chọn lại hồ sơ đã duyệt có file {label} hợp lệ. ({detail})") from error


if __name__ == "__main__":
    try:
        preflight(Path(sys.argv[1]).resolve(), json.load(sys.stdin))
    except (ImportError, OSError, ValueError, KeyError, TypeError) as error:
        sys.exit(str(error))
