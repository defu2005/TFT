from copy import deepcopy
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from replay_tool_student import propose


class ReplayCheckpointTest(unittest.TestCase):
    def test_field_uses_physical_slot_and_stale_roster_blocks(self):
        def known(value):
            return dict(status="observed", value=value)

        at = dict(frame=12, pts=42, timeBase=[1, 30])
        hud = dict(schemaVersion="tft.runtime.observation.v1", at=at, gold=known(0),
                   level=known(2), hp=known(90), xp=dict(current=known(0)), rerollPrice=known(2),
                   context=dict(at=at, eligible=True, phase="planning", view="self"),
                   shop=[known(dict(kind="empty")) for _ in range(5)])
        roster = dict(view="self", board=dict(complete=True, units=[]),
                      bench=dict(complete=True, units=[dict(slot=7, id="A", stars=1, itemCount=0)]))
        row = dict(observation=hud, inventory=dict(at=deepcopy(at), roster=roster,
                                                   standardPlanningControls=True))
        model = dict(w=np.ones((39, 1)), v=np.zeros((1, 26)), skill=np.zeros(25))
        model["v"][0, 17] = 1
        self.assertEqual(propose(row, model)["proposal"]["slot"], 7)
        row["inventory"]["at"]["pts"] += 1
        self.assertIn("bench", propose(row, model)["missing"])
