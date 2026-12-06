from __future__ import annotations

import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = pathlib.Path(__file__).resolve().parents[1] / "scripts"
REFERENCES = pathlib.Path(__file__).resolve().parents[1] / "references"
sys.path.insert(0, str(SCRIPTS))
import sanity_check_vod_output as sanity  # noqa: E402


def doc(*rows, duration=20_000_000_000):
    return {"duration_ns": duration, "timeline": list(rows), "events": [], "coverage": {}, "boundary_candidates": []}


def codes(result):
    return {issue["code"] for issue in result["errors"]}


class SanityChecks(unittest.TestCase):
    def test_stage_and_level_regressions(self):
        result = sanity.validate_document(doc(
            {"vod_ns": 0, "stage": "3-1", "level": 5},
            {"vod_ns": 1_000_000_000, "stage": "2-7", "level": 4},
        ))
        self.assertTrue({"stage_regression", "level_regression"} <= codes(result))

    def test_carousel_neutral_unknown_stages_do_not_reset_progression(self):
        result = sanity.validate_document(doc(
            {"vod_ns": 0, "stage": "3-1"},
            {"vod_ns": 1, "stage": "carousel"},
            {"vod_ns": 2, "stage": "neutral"},
            {"vod_ns": 3, "stage": "unknown"},
            {"vod_ns": 4, "stage": "2-7"},
        ))
        self.assertIn("stage_regression", codes(result))

    def test_unverified_stage_and_level_do_not_poison_monotonic_tracking(self):
        result = sanity.validate_document(doc(
            {"vod_ns": 0, "stage": "3-1", "level": 5},
            {"vod_ns": 1, "stage": "1-1", "stage_status": "ambiguous", "level": 1, "level_status": "unreviewed"},
            {"vod_ns": 2, "stage": "3-2", "level": 6},
        ))
        self.assertNotIn("stage_regression", codes(result))
        self.assertNotIn("level_regression", codes(result))

    def test_valid_progression_and_null_values(self):
        result = sanity.validate_document(doc(
            {"vod_ns": 0, "stage": "2-1", "level": 4, "hp": 100, "gold": 10},
            {"vod_ns": 1_000_000_000, "stage": "2-2", "level": None, "hp": 80, "gold": 8},
            {"vod_ns": 2_000_000_000, "stage": "3-1", "level": 5, "hp": 80, "gold": 15},
        ))
        self.assertEqual(result["errors"], [])

    def test_verified_and_observed_zero_gold_are_valid(self):
        result = sanity.validate_document(doc(
            {"vod_ns": 0, "gold": 0, "gold_status": "verified", "level": 0, "level_status": "observed"},
        ))
        self.assertNotIn("unknown_zero", codes(result))
        self.assertIn("invalid_level", codes(result))

    def test_unknown_zero_statuses_fail_and_level_zero_is_always_invalid(self):
        result = sanity.validate_document(doc(
            {"vod_ns": 0, "gold": 0, "gold_status": "unknown", "level": 0, "level_status": "observed"},
            {"vod_ns": 1, "gold": 0, "gold_status": "ambiguous", "level": 0, "level_status": "unreviewed"},
            {"vod_ns": 2, "level": 12},
            {"vod_ns": 3, "level": 0.0},
        ))
        self.assertIn("unknown_zero", codes(result))
        self.assertIn("invalid_level", codes(result))

    def test_nested_shop_price_zero_is_checked(self):
        result = sanity.validate_document(doc({
            "vod_ns": 0,
            "shop": [{"champion": "Ahri", "price": 0, "price_status": "ambiguous"}],
        }))
        self.assertIn("unknown_zero", codes(result))

    def test_hp_gold_ranges_and_catastrophic_hp_drop(self):
        result = sanity.validate_document(doc(
            {"vod_ns": 0, "hp": 100, "gold": 20},
            {"vod_ns": 1_000_000_000, "hp": 0, "gold": 20},
            {"vod_ns": 2_000_000_000, "hp": 101, "gold": 301},
            {"vod_ns": 3_000_000_000, "hp": -1, "gold": -1},
        ))
        self.assertIn("implausible_hp_delta", codes(result))
        self.assertGreaterEqual(sum(e["code"] == "invalid_hp" for e in result["errors"]), 2)
        self.assertGreaterEqual(sum(e["code"] == "invalid_gold" for e in result["errors"]), 2)

    def test_ambiguous_hud_values_do_not_poison_delta_tracking(self):
        result = sanity.validate_document(doc(
            {"vod_ns": 0, "hp": 100, "gold": 10},
            {"vod_ns": 1, "hp": 0, "hp_status": "ambiguous", "gold": 300, "gold_status": "obscured"},
            {"vod_ns": 2, "hp": 95, "gold": 12},
        ))
        self.assertNotIn("implausible_hp_delta", codes(result))
        self.assertNotIn("implausible_gold_delta", codes(result))

    def test_nested_lexicon_names_cover_raw_and_canonical_containers(self):
        result = sanity.validate_document(doc({
            "vod_ns": 0,
            "board": [{"unit": "Ahri", "traits": ["Arcanist"]}],
            "bench": [{"champion_id": "miss fortune"}],
            "shop": [{"riotId": "DA_LeeSin19"}],
            "traits": [{"trait_id": "arcanist"}],
            "slots": [{"championName": "NotAChampion"}],
            "units": [{"unit_id": "AlsoFake"}],
            "events": [{"champion": "UnknownChampion", "trait": "FakeTrait"}],
        }))
        errors = [e for e in result["errors"] if e["code"] == "unknown_lexicon_name"]
        self.assertEqual(len(errors), 3)
        self.assertTrue(any("slots" in e["path"] for e in errors))
        self.assertTrue(any("events" in e["path"] for e in errors))

    def test_empty_and_empty_marker_names_are_accepted(self):
        result = sanity.validate_document(doc({
            "vod_ns": 0,
            "board": [{"champion": "", "unit": "empty"}],
            "traits": [{"trait": None}],
        }))
        self.assertNotIn("unknown_lexicon_name", codes(result))

    def test_dict_grouped_lexicon_is_supported(self):
        with tempfile.TemporaryDirectory() as tmp:
            lex = pathlib.Path(tmp) / "lex.json"
            lex.write_text(json.dumps({"champions": {"ahri": {"id": "ahri", "name": "Ahri"}},
                                       "traits": {"arcanist": {"id": "arcanist", "name": "Arcanist"}}}), encoding="utf-8")
            result = sanity.validate_document(doc({"vod_ns": 0, "board": [{"champion": "Ahri"}], "traits": [{"trait": "NotATrait"}]}), lex)
        errors = [e for e in result["errors"] if e["code"] == "unknown_lexicon_name"]
        self.assertEqual([e["value"] for e in errors], ["NotATrait"])

    def test_candidate_invariant_flattens_nested_candidates_and_uses_row_status(self):
        result = sanity.validate_document(doc({
            "vod_ns": 0,
            "fields": {"champion": {"value": "Ahri", "candidates": ["Ahri"]}},
            "status": "verified",
        }))
        self.assertIn("candidate_verified", codes(result))

    def test_candidate_invariant_flattens_nested_container_candidates(self):
        result = sanity.validate_document(doc({
            "vod_ns": 0,
            "hud": {"gold": {"value": 0, "status": "verified", "candidates": [0]}},
        }))
        self.assertIn("candidate_verified", codes(result))

    def test_missing_or_non_list_timeline_is_invalid(self):
        self.assertIn("invalid_timeline", codes(sanity.validate_document({})))
        self.assertIn("invalid_timeline", codes(sanity.validate_document({"timeline": {}})))

    def test_non_dict_timeline_rows_are_invalid(self):
        result = sanity.validate_document({"timeline": [{"vod_ns": 0}, "bad"]})
        self.assertIn("invalid_timeline_row", codes(result))

    def test_pts_timestamp_fallback_when_vod_timestamp_is_null(self):
        result = sanity.validate_document(doc(
            {"vod_ns": None, "pts_ns": 1_000_000_000, "stage": "3-1"},
            {"vod_ns": None, "pts_ns": 2_000_000_000, "stage": "2-7"},
        ))
        self.assertIn("stage_regression", codes(result))

    def test_high_unknown_ratio_counts_omissions_and_unknown_literals(self):
        result = sanity.validate_document(doc(
            {},
            {"hp": "unknown", "gold": "?", "level": "", "stage": None, "xp": None},
        ))
        self.assertIn("high_unknown_ratio", codes(result))

    def test_frozen_timeline_ignores_metadata_and_supports_single_field_state(self):
        result = sanity.validate_document(doc(*[
            {"vod_ns": i * 3_000_000_000, "hp": 50, "confidence": 0.5, "image_path": f"frame{i}.png", "time_s": i, "unlisted_frame_metadata": f"meta{i}"}
            for i in range(5)
        ]))
        self.assertIn("frozen_timeline", codes(result))

    def test_frozen_timeline_not_reported_for_short_clip(self):
        result = sanity.validate_document(doc(
            *[{"vod_ns": i * 1_000_000_000, "hp": 50, "stage": "2-1", "gold": 10, "level": 4, "xp": "2/10"} for i in range(5)],
            duration=5_000_000_000,
        ))
        self.assertTrue(result["valid"], result)
        self.assertNotIn("frozen_timeline", codes(result))
        self.assertNotIn("suspected_fixture_copy", codes(result))

    def test_coderabbit_fixes_nested_economy_strings_candidates_30fps_and_nonfinite(self):
        nested = sanity.validate_document(doc({
            "vod_ns": 0, "stage": "2-1", "hp": 100, "xp": "0/10",
            "state": {"economy": {"gold": 301, "level": 12}},
        }))
        self.assertTrue({"invalid_gold", "invalid_level"} <= codes(nested))

        str_shop = sanity.validate_document(doc({
            "vod_ns": 0, "stage": "2-1", "hp": 100, "gold": 10, "level": 4, "xp": "0/10",
            "shop": ["NotAChampion"],
        }))
        self.assertIn("unknown_lexicon_name", codes(str_shop))

        inline_cand = sanity.validate_document(doc({
            "vod_ns": 0,
            "board": [{"champion": {"value": "Ahri", "status": "verified", "candidates": ["Ahri"]}}],
        }))
        self.assertIn("candidate_verified", codes(inline_cand))

        thirty_fps = sanity.validate_document(doc(
            *[
                {
                    "vod_ns": i * 33_333_333,
                    "stage": "2-5", "view": "combat", "timer": 17, "hp": 96, "gold": 21, "level": 4, "xp": "2/10",
                }
                for i in range(6)
            ],
            {"vod_ns": 20_000_000_000, "stage": "2-6", "view": "self", "timer": 29, "hp": 93, "gold": 28, "level": 4, "xp": "4/10"},
            duration=20_000_000_000,
        ))
        self.assertTrue(thirty_fps["valid"], thirty_fps)

        huge_int_and_inf = sanity.validate_document(doc({
            "vod_ns": 0, "stage": "2-1", "xp": "0/10", "level": 10**401, "hp": float("inf"), "gold": float("inf"),
        }))
        self.assertTrue({"invalid_level", "invalid_hp", "invalid_gold"} <= codes(huge_int_and_inf))

        with tempfile.TemporaryDirectory() as tmp:
            lex = pathlib.Path(tmp) / "lex.json"
            lex.write_text(json.dumps({"champions": ["Ahri"], "traits": ["Arcanist"]}), encoding="utf-8")
            str_trait = sanity.validate_document(doc({
                "vod_ns": 0, "stage": "2-1", "hp": 100, "gold": 10, "level": 4, "xp": "0/10",
                "traits": ["NotATrait"],
            }), lex)
        self.assertIn("unknown_lexicon_name", codes(str_trait))

    def test_frozen_timeline_allows_timer_countdown_and_flags_identical_timer(self):
        countdown = sanity.validate_document(doc(
            *[
                {
                    "vod_ns": i * 3_000_000_000,
                    "stage": "2-5",
                    "view": "combat",
                    "timer": 17 - i,
                    "hp": 96,
                    "gold": 21,
                    "level": 4,
                    "xp": "2/10",
                }
                for i in range(6)
            ],
            duration=15_000_000_000,
        ))
        self.assertTrue(countdown["valid"], countdown)

        stuck_timer = sanity.validate_document(doc(
            *[
                {
                    "vod_ns": i * 3_000_000_000,
                    "stage": "2-5",
                    "view": "combat",
                    "timer": 17,
                    "hp": 96,
                    "gold": 21,
                    "level": 4,
                    "xp": "2/10",
                }
                for i in range(6)
            ],
            duration=15_000_000_000,
        ))
        self.assertIn("frozen_timeline", codes(stuck_timer))

    def test_roi_example_and_synthetic_copy_markers_are_rejected(self):
        roi = sanity.validate_document(doc({"vod_ns": 0, "source": "roi-720p-example.json"}))
        synthetic = sanity.validate_document(doc({"vod_ns": 0, "scope": "synthetic fixture"}))
        self.assertIn("suspected_fixture_copy", codes(roi))
        self.assertIn("suspected_fixture_copy", codes(synthetic))

    def test_varied_synthetic_fixture_rows_are_rejected(self):
        result = sanity.validate_document(doc(
            {"vod_ns": 0, "frame": 0, "scope": "synthetic", "hp": 100},
            {"vod_ns": 1, "frame": 1, "scope": "synthetic", "hp": 99},
        ))
        self.assertIn("suspected_fixture_copy", codes(result))

    def test_cli_json_is_utf8_readable_and_strict_returns_nonzero(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = pathlib.Path(tmp) / "draft.json"
            invalid_name = "invalid-name-" + chr(233)
            source.write_text(json.dumps(doc(
                {"vod_ns": 0, "stage": "3-1", "champion": invalid_name},
                {"vod_ns": 1_000_000_000, "stage": "2-1", "champion": invalid_name},
            ), ensure_ascii=False), encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(SCRIPTS / "sanity_check_vod_output.py"), str(source), "--strict", "--json"],
                capture_output=True, encoding="utf-8",
            )
        self.assertEqual(result.returncode, 1)
        self.assertIn("invalid-name-" + chr(233), result.stdout)
        self.assertEqual(json.loads(result.stdout)["valid"], False)

    def test_cli_input_error_always_returns_nonzero(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = pathlib.Path(tmp) / "missing.json"
            result = subprocess.run(
                [sys.executable, str(SCRIPTS / "sanity_check_vod_output.py"), str(missing), "--json"],
                capture_output=True, encoding="utf-8",
            )
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(json.loads(result.stdout)["errors"][0]["code"], "input_error")

    def test_roi_reference_shape_is_never_accepted_as_timeline_output(self):
        roi = json.loads((REFERENCES / "roi-720p-example.json").read_text(encoding="utf-8"))
        result = sanity.validate_document(roi)
        self.assertFalse(result["valid"])

    def test_events_only_player_scoped_scouting_and_benign_prose_limitations(self):
        events_only = sanity.validate_document({
            "coverage": {},
            "boundary_candidates": [],
            "timeline": [],
            "events": [{"pts_ns": 1_000_000_000, "kind": "buy", "champion": "Ahri"}],
            "limitations": ["No synthetic data were used."],
        })
        self.assertTrue(events_only["valid"], events_only)

        scouting = sanity.validate_document(doc(
            {"vod_ns": 0, "owner_id": "self", "view_mode": "self", "stage": "3-1", "hp": 96, "gold": 25, "level": 6, "xp": "0/20"},
            {"vod_ns": 1_000_000_000, "owner_id": "opponent_2", "view_mode": "scout", "stage": "3-1", "hp": 32, "level": 4, "self": {"hp": 96, "level": 6}, "xp": "0/20"},
            {"vod_ns": 2_000_000_000, "owner_id": "self", "view_mode": "self", "stage": "3-1", "hp": 96, "gold": 25, "level": 6, "xp": "0/20"},
        ))
        self.assertTrue(scouting["valid"], scouting)

        self_regression = sanity.validate_document(doc(
            {"vod_ns": 0, "owner_id": "self", "view_mode": "self", "stage": "3-1", "hp": 96, "gold": 25, "level": 6, "xp": "0/20"},
            {"vod_ns": 1_000_000_000, "owner_id": "opponent_2", "view_mode": "scout", "stage": "3-1", "hp": 32, "level": 7, "self": {"hp": 96, "level": 5}, "xp": "0/20"},
        ))
        self.assertIn("level_regression", codes(self_regression))

        unidentified_scouts = sanity.validate_document(doc(
            {"vod_ns": 0, "view_mode": "scout", "stage": "3-1", "hp": 80, "level": 8, "xp": "0/20"},
            {"vod_ns": 1_000_000_000, "view_mode": "scout", "stage": "3-1", "hp": 40, "level": 4, "xp": "0/20"},
        ))
        self.assertTrue(unidentified_scouts["valid"], unidentified_scouts)

        opp_hud_eq_self = sanity.validate_document(doc(
            {"vod_ns": 0, "owner_id": "opponent_2", "view_mode": "scout", "stage": "3-1", "hp": 80, "hud": {"level": 6}, "self": {"hp": 96, "level": 4}, "xp": "0/20"},
            {"vod_ns": 1_000_000_000, "owner_id": "opponent_2", "view_mode": "scout", "stage": "3-1", "hp": 80, "hud": {"level": 4}, "self": {"hp": 96, "level": 4}, "xp": "0/20"},
        ))
        self.assertIn("level_regression", codes(opp_hud_eq_self))

        nested_prov = sanity.validate_document(doc({
            "vod_ns": 0, "stage": "3-1", "hp": 96, "gold": 20, "level": 5, "xp": "0/20",
            "provenance": {"description": "synthetic fixture"},
        }))
        self.assertIn("suspected_fixture_copy", codes(nested_prov))

        mixed_neg = sanity.validate_document(doc({
            "vod_ns": 0, "stage": "3-1", "hp": 96, "gold": 20, "level": 5, "xp": "0/20",
            "source": "synthetic fixture; not synthetic audio",
        }))
        self.assertIn("suspected_fixture_copy", codes(mixed_neg))

    def test_ocr_crops_scope_allows_partial_crop_fields_and_rejects_all_unreadable(self):
        crop_doc = {
            "scope": {
                "timeline_mode": "ocr-crops",
                "requested_fields": ["match.stage", "self.gold", "self.level", "self.shop"],
            },
            "timeline": [
                {"pts_ns": 0, "status": "observed", "gold": None, "gold_status": "obscured",
                 "level": None, "level_status": "obscured", "stage": None, "stage_status": "obscured",
                 "shop": ["unknown"] * 5, "shop_status": "obscured"},
                {"pts_ns": 1_000_000_000, "status": "observed", "gold": None, "gold_status": "obscured",
                 "level": None, "level_status": "obscured", "stage": "2-3", "stage_status": "observed",
                 "shop": ["syndra", "unknown", "empty", "renataglasc", "empty"], "shop_status": "obscured"},
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            lex = pathlib.Path(tmp) / "lex.json"
            lex.write_text(json.dumps({"champions": ["Syndra", "Renata Glasc"], "traits": []}), encoding="utf-8")
            ok_res = sanity.validate_document(crop_doc, lex)
            self.assertTrue(ok_res["valid"], ok_res)

            all_dark = json.loads(json.dumps(crop_doc))
            all_dark["timeline"][1]["stage"] = None
            all_dark["timeline"][1]["stage_status"] = "obscured"
            all_dark["timeline"][1]["shop"] = ["unknown"] * 5
            fail_res = sanity.validate_document(all_dark, lex)
            self.assertIn("high_unknown_ratio", codes(fail_res))

            zero_unknown = json.loads(json.dumps(crop_doc))
            zero_unknown["timeline"][0]["gold"] = 0
            zero_res = sanity.validate_document(zero_unknown, lex)
            self.assertIn("unknown_zero", codes(zero_res))

            structured_shop = {
                "scope": {"timeline_mode": "ocr-crops", "requested_fields": ["self.shop"]},
                "timeline": [
                    {"pts_ns": 0, "shop": [{"champion": "Syndra"}], "shop_status": "observed"},
                ],
            }
            struct_ok = sanity.validate_document(structured_shop, lex)
            self.assertTrue(struct_ok["valid"], struct_ok)

            structured_unknown = {
                "scope": {"timeline_mode": "ocr-crops", "requested_fields": ["self.shop"]},
                "timeline": [
                    {"pts_ns": 0, "shop": [{"champion": {"value": "Syndra", "status": "unknown"}}, {"champion": "unknown"}], "shop_status": "observed"},
                ],
            }
            struct_fail = sanity.validate_document(structured_unknown, lex)
            self.assertIn("high_unknown_ratio", codes(struct_fail))

    def test_ocr_crops_scope_allows_nonmonotonic_samples_while_preserving_bounds_and_full_vod_checks(self):
        nonmonotonic_crops = {
            "scope": {
                "timeline_mode": "ocr-crops",
                "requested_fields": ["match.stage", "self.gold", "self.level", "self.shop"],
            },
            "timeline": [
                {"pts_ns": 0, "status": "observed", "stage": "6-3", "stage_status": "observed",
                 "level": 8, "level_status": "observed", "gold": 60, "gold_status": "observed",
                 "hp": 45, "hp_status": "observed", "shop": ["Syndra"]},
                {"pts_ns": 1_000_000_000, "status": "observed", "stage": "2-2", "stage_status": "observed",
                 "level": 4, "level_status": "observed", "gold": 4, "gold_status": "observed",
                 "hp": 96, "hp_status": "observed", "shop": ["Renata Glasc"]},
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            lex = pathlib.Path(tmp) / "lex.json"
            lex.write_text(json.dumps({"champions": ["Syndra", "Renata Glasc"], "traits": []}), encoding="utf-8")
            ok_res = sanity.validate_document(nonmonotonic_crops, lex)
            self.assertTrue(ok_res["valid"], ok_res)

            out_of_bounds = json.loads(json.dumps(nonmonotonic_crops))
            out_of_bounds["timeline"][1]["level"] = 12
            out_of_bounds["timeline"][1]["gold"] = 301
            out_of_bounds["timeline"][0]["gold"] = 0
            out_of_bounds["timeline"][0]["gold_status"] = "unknown"
            oob_res = sanity.validate_document(out_of_bounds, lex)
            self.assertTrue({"invalid_level", "invalid_gold", "unknown_zero"} <= codes(oob_res), oob_res)

            full_vod = {
                "timeline": nonmonotonic_crops["timeline"],
            }
            full_res = sanity.validate_document(full_vod, lex)
            self.assertTrue(
                {"stage_regression", "level_regression", "implausible_hp_delta"} <= codes(full_res),
                full_res,
            )


if __name__ == "__main__":
    unittest.main()
