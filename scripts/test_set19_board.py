import unittest

from PIL import Image

from set19_board import BoardReader


def signature(color):
    return bytes(color * 64).hex()


def anchor(box, color):
    return {"box": box, "signatures": [signature(color)]}


class BoardReaderTests(unittest.TestCase):
    def setUp(self):
        self.profile = {
            "size": [100, 100], "match_id": "m",
            "round": {"stage": 4, "round": 3, **anchor([0, 0, .1, .1], [160, 90, 60])},
            "views": [{
                "view": "scouting", "owner": "a", "calibration_id": "rotated",
                "orientation": "rot180",
                "anchors": [anchor([0, .1, .1, .2], [10, 30, 220]), anchor([0, .2, .1, .3], [0, 190, 80])],
                "cells": [
                    {"row": 0, "col": 6, "box": [.1, .1, .2, .2],
                     "offers": {"gragas": [signature([240, 40, 30])]}},
                    {"row": 1, "col": 3, "box": [.1, .2, .2, .3],
                     "offers": {"empty": [signature([12, 54, 74])]}},
                    {"row": 3, "col": 0, "box": [.1, .3, .2, .4],
                     "offers": {"gragas": [signature([240, 40, 30])], "empty": [signature([12, 54, 74])]}},
                ],
            }],
        }
        self.image = Image.new("RGB", (100, 100))
        for box, color in [((0, 0, 10, 10), (160, 90, 60)), ((0, 10, 10, 20), (10, 30, 220)),
                           ((0, 20, 10, 30), (0, 190, 80)), ((10, 10, 20, 20), (240, 40, 30)),
                           ((10, 20, 20, 30), (12, 54, 74))]:
            self.image.paste(color, box)
        self.context = {"view": "scouting", "phase": "unknown", "eligible": False}

    def test_rotated_board_emits_schema_positions_and_explicit_empty_only(self):
        result = BoardReader(self.profile, self.image.size).observe(self.image.crop, self.context, 1500123)
        roster = result["opponent_board"]["value"]
        self.assertEqual(roster["owner_id"]["value"], "a")
        self.assertEqual(roster["enumeration"], "partial")
        self.assertEqual(len(roster["units"]), 1)
        self.assertEqual(roster["units"][0]["identity"]["value"], {"id": "gragas", "display_name": None})
        self.assertEqual(roster["units"][0]["position"]["value"],
                         {"zone": "board", "row": 3, "col": 0, "calibration_id": "rotated"})
        self.assertEqual([(x["value"]["row"], x["value"]["col"]) for x in result["empty_cells"]], [(2, 3)])

    def test_scope_camera_and_ambiguous_matching_fail_closed(self):
        reader = BoardReader(self.profile, self.image.size)
        self.assertEqual(reader.observe(self.image.crop, {**self.context, "phase": "transition"}, 10)["reason"],
                         "board_context_closed")
        self.image.paste((0, 0, 0), (0, 20, 10, 30))
        self.assertEqual(reader.observe(self.image.crop, self.context, 20)["reason"], "board_owner_unknown")
        self.image.paste((0, 190, 80), (0, 20, 10, 30))
        self.profile["views"][0]["cells"][0]["offers"]["empty"] = [signature([240, 40, 30])]
        reader = BoardReader(self.profile, self.image.size)
        result = reader.observe(self.image.crop, self.context, 30)
        self.assertEqual(result["opponent_board"]["status"], "untested")
        self.assertEqual(len(result["empty_cells"]), 1)

    def test_scout_camera_anchors_can_certify_arena_color_that_looks_like_a_portal(self):
        view = self.profile["views"][0]
        view["allow_portal_overlap"] = True
        view["anchors"].append(anchor([0, .3, .1, .4], [80, 60, 200]))
        self.image.paste((80, 60, 200), (0, 30, 10, 40))
        context = {**self.context, "phase": "transition", "evidence": ["scouting", "transition"]}
        reader = BoardReader(self.profile, self.image.size)
        self.assertTrue(reader.observe(self.image.crop, context, 10)["confirmedScoutCamera"])
        self.image.paste((0, 0, 0), (0, 30, 10, 40))
        self.assertNotIn("opponent_board", reader.observe(self.image.crop, context, 11))

    def test_distinct_logical_tiles_require_distinct_image_patches(self):
        cells = self.profile["views"][0]["cells"]
        cells[1]["box"] = cells[0]["box"]
        with self.assertRaisesRegex(ValueError, "duplicate board crop"):
            BoardReader(self.profile, self.image.size)
