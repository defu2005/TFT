import json
from pathlib import Path
import sys
import tempfile
import unittest
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[2]
SWARM_DIR = REPO_ROOT / "tools" / "swarm-factory"
EVIDENCE_DIR = REPO_ROOT / "scripts" / "evidence"
for d in (SWARM_DIR, EVIDENCE_DIR):
    if str(d) not in sys.path:
        sys.path.insert(0, str(d))

import active_learning_labeler as al  # noqa: E402
import codex_vod_discovery as cvd  # noqa: E402
import drive_vod_indexer as dvi  # noqa: E402


class _StubReader:
    def __init__(self, gold: int = 21, level: int = 4, conf: float = 96.0) -> None:
        self._gold = gold
        self._level = level
        self._conf = conf

    def read(self, _im: Image.Image) -> dict:
        return {
            "hudDetected": True,
            "gold": self._gold,
            "level": self._level,
            "confidences": {"gold": self._conf, "level": self._conf},
        }


class TestVodAcceleratorAndActiveLearning(unittest.TestCase):
    def test_drive_vod_indexer_groups_twitch_parts_resolves_patch_and_guards_sealed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cal_dir = root / "Recls_VOD2938206497_TFT_Set19"
            cal_dir.mkdir(parents=True)
            (cal_dir / "README_VOD2938206497.txt").write_text(
                "TFT Set 19 patch 19.1b ranked VOD uploaded 2026-12-06", encoding="utf-8"
            )
            for part in ("Part001", "Part002"):
                (cal_dir / f"Recls_VOD2938206497_Game02_{part}.mp4").write_bytes(b"fake-mp4")

            untagged = root / "misc_game.mp4"
            untagged.write_bytes(b"unknown-vid")

            doc = dvi.index_drive_vods(root, split="calibration", compute_sha256=True)
            self.assertEqual(doc["schema"], dvi.SCHEMA_DRIVE_INDEX)
            self.assertEqual(doc["total_files"], 3)
            self.assertEqual(doc["groups_count"], 2)

            tw_group = next(g for g in doc["groups"] if g["group_key"] == "twitch:2938206497:game02")
            self.assertEqual(tw_group["part_count"], 2)
            self.assertEqual(tw_group["set_id"], "set19")
            self.assertEqual(tw_group["patch_id"], "19.1b")

            unk = next(f for f in doc["files"] if f["file_name"] == "misc_game.mp4")
            self.assertIsNone(unk["patch_id"])
            self.assertEqual(len(unk["sha256"]), 64)

            sealed = root / "holdout-sealed"
            sealed.mkdir()
            (sealed / "secret.mp4").write_bytes(b"x")
            with self.assertRaises(ValueError):
                dvi.index_drive_vods(root, split="calibration")

    def test_active_learning_fast_1x_vs_auto_3x_tiebreak(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            frames = []
            for idx in range(4):
                fp = root / f"f{idx+1:02d}.png"
                Image.new("RGB", (64, 64), (20, 40, 60)).save(fp)
                frames.append({"frame_idx": idx + 1, "t_sec": idx * 4.0, "filename": fp.name, "path": str(fp)})

            manifest = root / "chunks_manifest.json"
            manifest.write_text(json.dumps({"chunks": [{"chunk_id": "c1", "frames": frames}]}), encoding="utf-8")

            good_frame = {
                "hud_visible": True,
                "stage": "2-5",
                "gold": 21,
                "level": 4,
                "hp": 96,
                "combat_phase": "combat",
                "board_unit_count": 4,
                "shop_slots": [{"slot": i, "champion": "Ashe", "price": 4} for i in range(1, 6)],
            }
            calls = []

            def _fast_gateway(endpoint, _api_key, _prompt, sheets, _mode, _timeout):
                calls.append((endpoint, len(sheets)))
                return {"choices": [{"message": {"content": json.dumps({"frames": [good_frame] * 4, "events": []})}}]}

            fast_res = al.label_segment_active(
                manifest,
                endpoint="http://127.0.0.1:3030",
                api_key="k",
                local_reader=_StubReader(gold=21, level=4),
                gateway_fn=_fast_gateway,
            )
            self.assertEqual(fast_res["tier"], "fast_1x")
            self.assertEqual(fast_res["sessions_used"], 1)
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0][1], 1)

            # Disagreement with high-conf Tier0 triggers 2 extra passes (3 total)
            calls.clear()
            batch = al.run_batch_active(
                [manifest],
                endpoints=["http://127.0.0.1:3030", "http://127.0.0.1:3031"],
                api_key="k",
                local_reader=_StubReader(gold=50, level=4),
                gateway_fn=_fast_gateway,
            )
            self.assertEqual(batch["tiebreak_3x_count"], 1)
            self.assertEqual(batch["segments"][0]["sessions_used"], 3)
            self.assertEqual(len(calls), 3)

            sealed_path = root / "holdout-sealed" / "chunks_manifest.json"
            sealed_path.parent.mkdir()
            sealed_path.write_text(manifest.read_text(encoding="utf-8"), encoding="utf-8")
            with self.assertRaises(ValueError):
                al.label_segment_active(sealed_path, endpoint="http://127.0.0.1:3030", api_key="k")

    def test_codex_vod_discovery_filters_dedupes_and_plans_shards(self) -> None:
        raw_entries = [
            {
                "webpage_url": "https://www.youtube.com/watch?v=3vTEH03Y2Jk",
                "title": "TFT Set 19 Patch 19.1 game",
                "duration": 1800,
                "upload_date": "20261205",
            },  # Exists in holdout-sealed.manifest.json -> must skip as duplicate
            {
                "webpage_url": "https://www.youtube.com/watch?v=NewSet19Vod",
                "title": "TFT Set 19 Hyper Roll fast game",
                "duration": 900,
                "upload_date": "20261206",
            },  # Side mode -> rejected_mode
            {
                "webpage_url": "https://www.youtube.com/watch?v=FreshSet19X",
                "title": "TFT Set 19 Patch 19.1b Challenger Climb",
                "channel": "Dishsoap",
                "duration": 2100,
                "upload_date": "20261206",
            },
        ]
        queue_doc = cvd.normalize_discovery_entries(raw_entries)
        self.assertEqual(queue_doc["schema"], cvd.QUEUE_SCHEMA)
        self.assertEqual(queue_doc["total_queued"], 1)
        self.assertEqual(queue_doc["skipped"]["duplicate"], 1)
        self.assertEqual(queue_doc["skipped"]["rejected_mode"], 1)
        item = queue_doc["items"][0]
        self.assertEqual(item["video_id"], "FreshSet19X")
        self.assertEqual(item["set_id"], "set19")
        self.assertEqual(item["patch_id"], "19.1b")

        plan = cvd.plan_codex_cloud_discovery_shards(list(cvd.DEFAULT_CHANNELS), shards=3)
        self.assertEqual(len(plan["jobs"]), 3)
        self.assertIn("youtube.com", plan["required_domains"])


if __name__ == "__main__":
    unittest.main()
