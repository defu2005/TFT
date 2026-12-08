import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[2]
SWARM_DIR = REPO_ROOT / "tools" / "swarm-factory"
EVIDENCE_DIR = REPO_ROOT / "scripts" / "evidence"
for d in (SWARM_DIR, EVIDENCE_DIR):
    if str(d) not in sys.path:
        sys.path.insert(0, str(d))

import active_learning_labeler as al  # noqa: E402
import codex_vod_discovery as cvd  # noqa: E402
import drive_vod_indexer as dvi  # noqa: E402

HAS_PIL = importlib.util.find_spec("PIL") is not None


class _StubReader:
    def __init__(self, gold: int = 21, level: int = 4, conf: float = 96.0) -> None:
        self._gold = gold
        self._level = level
        self._conf = conf

    def read(self, _im) -> dict:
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

            holdout_idx = dvi.index_drive_vods(sealed, split="holdout-sealed")
            with self.assertRaises(ValueError):
                dvi.extract_smart_frames(holdout_idx, root / "out_frames")
            with self.assertRaises(ValueError):
                dvi.extract_smart_frames({"split": "calibration", "files": holdout_idx["files"]}, root / "out_frames")
            with self.assertRaises(ValueError):
                dvi.extract_smart_frames({"split": "calibration", "files": []}, root / "out", fps=0.0)

    def test_active_learning_normalization_guards_and_transport(self) -> None:
        with mock.patch.dict("os.environ", {}, clear=True):
            with self.assertRaises(ValueError):
                al.run_batch_active([], endpoints=["http://127.0.0.1:3030"], api_key=None)  # type: ignore[arg-type]

        with self.assertRaises(ValueError):
            al.run_batch_active([], endpoints=["http://example.com:3030"], api_key="secret")

        # Unknown hud_visible clears ALL 16 rich domains (unknown != 0)
        norm_unknown = al._normalize_frame(
            {
                "hud_visible": None,
                "gold": 12,
                "level": 4,
                "board_unit_count": 3,
                "board_units": [{"champion": "Ashe", "star": 2}],
                "traits": [{"name": "Freljord", "count": 2}],
                "augments": {"chosen": ["Rich Get Richer"]},
            },
            0.0,
            1,
        )
        self.assertIsNone(norm_unknown["gold"])
        self.assertIsNone(norm_unknown["board_units"])
        self.assertIsNone(norm_unknown["traits"])
        self.assertIsNone(norm_unknown["augments"])
        self.assertIsNone(al._strip_json('{"frames":[{"gold": NaN}]}'))
        self.assertIsNone(al._opt_int(-1))

        # Full 16-domain validation & out-of-bounds hex/star/bbox guards
        rich = al._normalize_frame(
            {
                "hud_visible": True,
                "view_mode": "combat",
                "stage": "2-5",
                "gold": 21,
                "level": 4,
                "xp": "4/10",
                "hp": 96,
                "combat_phase": "combat",
                "board_unit_count": 1,
                "board_units": [
                    {
                        "owner": "self",
                        "champion": "Ashe",
                        "star": 2,
                        "hex": {"row": 0, "col": 6},
                        "items": ["Guinsoo's Rageblade"],
                        "bbox_norm": [0.45, 0.35, 0.55, 0.52],
                    },
                    {
                        "owner": "bogus",
                        "champion": "BadHex",
                        "star": 9,
                        "hex": {"row": 9, "col": 0},
                        "bbox_norm": [0.9, 0.2, 0.1, 0.5],
                    },
                ],
                "bench_units": [{"slot": 1, "champion": "Vi", "star": 1, "items": []}],
                "item_bench": ["B.F. Sword"],
                "traits": [{"name": "Bruiser", "count": 2, "tier": "bronze"}],
                "augments": {"chosen": ["Pump Up I"], "offered": None},
                "lobby_hp": [{"player": "Me", "hp": 96, "is_self": True}],
            },
            4.0,
            2,
        )
        self.assertEqual(rich["view_mode"], "combat")
        self.assertEqual(rich["xp"], "4/10")
        self.assertEqual(rich["board_units"][0]["hex"], {"row": 0, "col": 6})
        self.assertEqual(rich["board_units"][0]["bbox_norm"], [0.45, 0.35, 0.55, 0.52])
        self.assertIsNone(rich["board_units"][1]["owner"])
        self.assertIsNone(rich["board_units"][1]["star"])
        self.assertIsNone(rich["board_units"][1]["hex"])
        self.assertIsNone(rich["board_units"][1]["bbox_norm"])
        self.assertEqual(rich["traits"][0]["name"], "Bruiser")

        evs = al._norm_events(
            [
                {
                    "t_sec": 4.5,
                    "type": "cast",
                    "actor_champion": "Ashe",
                    "actor_owner": "self",
                    "actor_hex": {"row": 0, "col": 6},
                    "target_champions": ["Sett"],
                    "target_hexes": [{"row": 3, "col": 2}],
                    "summary": "Ashe volley hits Sett",
                }
            ]
        )
        self.assertEqual(evs[0]["type"], "cast")
        self.assertEqual(evs[0]["actor_hex"], {"row": 0, "col": 6})
        self.assertEqual(evs[0]["target_hexes"], [{"row": 3, "col": 2}])

        diffs = al._tier0_disagreements(
            [{"hudDetected": True, "gold": 21, "level": 4, "goldConf": 95.0, "levelConf": 95.0}],
            [{"t_sec": 0.0, "hud_visible": False, "gold": None, "level": None}],
        )
        self.assertEqual(len(diffs), 1)

    @unittest.skipUnless(HAS_PIL, "Pillow not installed in minimal Python environment")
    def test_active_learning_fast_1x_vs_auto_3x_tiebreak(self) -> None:
        from PIL import Image  # noqa: PLC0415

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
                "view_mode": "combat",
                "stage": "2-5",
                "gold": 21,
                "level": 4,
                "xp": "4/10",
                "hp": 96,
                "combat_phase": "combat",
                "board_unit_count": 1,
                "shop_slots": [{"slot": i, "champion": "Ashe", "price": 4, "purchased": False} for i in range(1, 6)],
                "board_units": [
                    {
                        "owner": "self",
                        "champion": "Ashe",
                        "star": 2,
                        "hex": {"row": 0, "col": 6},
                        "items": ["Infinity Edge"],
                        "bbox_norm": [0.5, 0.3, 0.6, 0.45],
                    }
                ],
                "bench_units": [],
                "item_bench": ["Sparring Gloves"],
                "traits": [{"name": "Freljord", "count": 2, "tier": "bronze"}],
                "augments": {"chosen": ["Pump Up"], "offered": None},
                "lobby_hp": [{"player": "Me", "hp": 96, "is_self": True}],
            }
            calls = []

            def _fast_gateway(endpoint, _api_key, _prompt, sheets, _mode, _timeout):
                calls.append((endpoint, len(sheets)))
                return {"choices": [{"message": {"content": json.dumps({"frames": [good_frame] * 4, "events": []})}}]}

            fast_res = al.label_segment_active(
                manifest,
                endpoint="http://127.0.0.1:3030",
                api_key="test-key",
                overlay_hex_grid=True,
                local_reader=_StubReader(gold=21, level=4),
                gateway_fn=_fast_gateway,
            )
            self.assertEqual(fast_res["tier"], "fast_1x")
            self.assertEqual(fast_res["sessions_used"], 1)
            self.assertEqual(fast_res["frames"][0]["board_units"][0]["champion"], "Ashe")
            self.assertEqual(fast_res["frames"][0]["traits"][0]["name"], "Freljord")
            self.assertEqual(len(calls), 1)

            calls.clear()
            batch = al.run_batch_active(
                [manifest],
                endpoints=["http://127.0.0.1:3030", "http://127.0.0.1:3031"],
                api_key="test-key",
                local_reader=_StubReader(gold=50, level=4),
                gateway_fn=_fast_gateway,
            )
            self.assertEqual(batch["schema"], al.SCHEMA_ACTIVE_BATCH)
            self.assertEqual(batch["tiebreak_3x_count"], 1)
            self.assertEqual(batch["segments"][0]["sessions_used"], 3)
            self.assertEqual(len(calls), 3)

            sealed_path = root / "holdout-sealed" / "chunks_manifest.json"
            sealed_path.parent.mkdir()
            sealed_path.write_text(manifest.read_text(encoding="utf-8"), encoding="utf-8")
            with self.assertRaises(ValueError):
                al.label_segment_active(sealed_path, endpoint="http://127.0.0.1:3030", api_key="test-key")

    def test_codex_vod_discovery_filters_dedupes_and_plans_shards(self) -> None:
        raw_entries = [
            {
                "webpage_url": "https://www.youtube.com/watch?v=3vTEH03Y2Jk",
                "title": "TFT Set 19 Patch 19.1 game",
                "duration": 1800,
                "upload_date": "20261205",
            },
            {
                "webpage_url": "https://www.youtube.com/watch?v=NewSet19Vod",
                "title": "TFT Set 19 Hyper Roll fast game",
                "duration": 900,
                "upload_date": "20261206",
            },
            {
                "webpage_url": "https://www.youtube.com/watch?v=Unrelated01",
                "title": "Cooking vlog no game",
                "duration": 1200,
                "upload_date": "20261206",
            },
            {
                "webpage_url": "https://www.youtube.com/watch?v=PbeSet19Vid",
                "title": "TFT Set 19 PBE Testing",
                "duration": 1800,
                "upload_date": "20261206",
            },
            {
                "id": "2939999999",
                "ie_key": "TwitchVod",
                "title": "TFT Set 19 Patch 19.1b Twitch VOD",
                "duration": 2100,
                "upload_date": "20261206",
            },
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
        self.assertEqual(queue_doc["total_queued"], 2)
        self.assertEqual(queue_doc["skipped"]["duplicate"], 1)
        self.assertEqual(queue_doc["skipped"]["rejected_mode"], 1)
        self.assertEqual(queue_doc["skipped"]["wrong_set"], 1)
        self.assertEqual(queue_doc["skipped"]["patch_conflict"], 1)
        tw = next(it for it in queue_doc["items"] if it["platform"] == "twitch")
        self.assertEqual(tw["canonical_url"], "https://www.twitch.tv/videos/2939999999")

        with self.assertRaises(ValueError):
            cvd.fetch_channel_metadata("--exec=evil")
        with self.assertRaises(ValueError):
            cvd.fetch_channel_metadata("https://evil.example.com/videos")

        plan = cvd.plan_codex_cloud_discovery_shards(list(cvd.DEFAULT_CHANNELS), shards=3)
        self.assertEqual(len(plan["jobs"]), 3)
        self.assertIn("youtube.com", plan["required_domains"])


if __name__ == "__main__":
    unittest.main()
