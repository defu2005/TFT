import unittest

from tft_sim.vod_legality import audit, check


class VodLegalityTests(unittest.TestCase):
    def setUp(self):
        self.obs = dict(stage="4-2", t_sec=725, gold=1, reroll_price=2,
                        combat_phase="planning", view_mode="self")
        self.case = dict(action="roll", before=dict(self.obs, t_sec=728.5, gold=8),
                         after=dict(stage="4-2", t_sec=729, gold=6, shop_changed=True))

    def test_intermediate_income_resolves_apparent_violation(self):
        row = audit(self.obs, self.case, "hold")
        self.assertEqual(row["initial"], "blocked")
        self.assertEqual(row["verdict"], "resolved_by_new_frame")
        self.assertEqual(row["agreement"], "different")
        self.assertIsNone(row["intent_confirmed"])
        self.assertEqual(audit(self.obs, self.case, "roll")["verdict"], row["verdict"])

    def test_observed_success_overrules_incomplete_mask(self):
        case = dict(self.case, before=dict(self.obs, gold=8, t_sec=728), mask_allowed=False)
        self.assertEqual(audit(self.obs, case)["verdict"], "rule_conflict")
        self.assertEqual(audit(case["before"], dict(case, mask_allowed=True))["verdict"], "consistent")

    def test_free_roll_and_unknowns(self):
        self.assertEqual(check("roll", dict(self.obs, reroll_price=0))[0], "allowed")
        for changes in (dict(reroll_price=None), dict(view_mode="other"), dict(gold=False)):
            self.assertEqual(check("roll", dict(self.obs, **changes))[0], "unknown")
        self.assertEqual(check("buy_1", dict(self.obs, bench_count=9, shop=[["X", 1]]))[0], "unknown")
        self.assertEqual(check("buy_xp", dict(self.obs, gold=4, xp="0/68", xp_price=4))[0], "allowed")
        self.assertEqual(check("level", dict(self.obs, gold=4, xp="0/68"))[0], "blocked")

    def test_unseen_or_ambiguous_actions_are_not_illegal(self):
        for case in [dict(self.case, after=dict(self.case["after"], gold=2)),
                     dict(self.case, action="mystery"), dict(self.case, after=dict(self.case["after"], stage="4-3"))]:
            self.assertEqual(audit(self.obs, case)["verdict"], "insufficient_evidence")
        with self.assertRaises(ValueError):
            audit(self.obs, dict(self.case, before=dict(self.obs, t_sec=729)))

    def test_rejection_needs_actual_rejection_and_rule_evidence(self):
        case = dict(action="roll", after=dict(stage="4-2", t_sec=726, gold=1))
        self.assertEqual(audit(self.obs, case)["verdict"], "insufficient_evidence")
        self.assertEqual(audit(self.obs, dict(case, client_rejected=True))["verdict"], "rejected_attempt")
        self.assertEqual(audit(self.obs, dict(self.case, client_rejected=True))["verdict"], "rule_conflict")

    def test_intermediate_frames_cannot_leak_across_actions(self):
        for mid in [dict(stage="4-2", t_sec=729, gold=4), dict(stage="4-3", t_sec=726, gold=4)]:
            with self.assertRaises(ValueError):
                audit(self.obs, dict(self.case, intermediate=[mid]))

    def test_recorded_audit_is_reproducible_and_bound_to_pov(self):
        import importlib.util
        import json
        from pathlib import Path
        root = Path(__file__).resolve().parents[2]
        spec = importlib.util.spec_from_file_location("audit_cli", root / "tft-sim/scripts/vod_action_audit.py")
        cli = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cli)
        raw = (root / "manifests/evidence/m1-teacher-robin-rich.json").read_bytes()
        evidence = json.loads((root / "manifests/evidence/m1-robin-action-windows.json").read_bytes())
        folder = root / "tft-sim/results/fixed"
        report = json.loads((folder / "m1-teacher-robin-rich-ab.json").read_bytes())
        result = cli.evaluate(raw, report, evidence)
        self.assertEqual(result, json.loads((folder / "m1-robin-action-audit.json").read_bytes()))
        self.assertEqual(result["rows"][5]["gold_path"], [1, 4, 8, 6])
        self.assertEqual([r["action"] for r in result["rows"][-3:]], ["buy_2", "roll", "buy_3"])
        self.assertIsNone(result["rows"][-2]["teacher"])
        self.assertTrue(all(not row["training_approved"] for row in result["rows"]))
        first = evidence["cases"][0]
        duplicate = dict(first, after=dict(first["after"], t_sec=first["after"]["t_sec"] + 0.01))
        with self.assertRaises(ValueError):
            cli.evaluate(raw, report, dict(evidence, cases=evidence["cases"] + [duplicate]))
        for wrong in (dict(evidence, seat="other"), dict(evidence, input_sha256="stale")):
            with self.assertRaises(ValueError):
                cli.evaluate(raw, report, wrong)

    def test_reward_tracking_and_competing_sources(self):
        from tft_sim.vod_legality import income_events
        a = dict(self.obs, loot_visible=True, bench_count=4)
        b = dict(a, t_sec=725.5, loot_visible=False, contact=True, bench_count=5)
        c = dict(b, t_sec=726, gold=3, contact=False, coins_on_board=True)
        rows = income_events([a, b, c])
        self.assertEqual([r["source"] for r in rows], ["pickup_candidate", "pickup_candidate"])
        self.assertEqual(rows[0]["net_gold"], 0)
        self.assertEqual(income_events([a, dict(b, contact=False, gold=3)])[0]["source"], "unknown")
        self.assertEqual(income_events([a, dict(b, gold=4, bench_count=3, cursor_on_removed_unit=True)])[0]["source"], "ambiguous")
        self.assertEqual(income_events([a, dict(b, gold=4, bench_count=3, cursor_on_removed_unit=True,
                                               contact=False)])[0]["source"], "sale_candidate")
        self.assertEqual(income_events([a, dict(b, gold=4, view_mode="other")]), [])
        self.assertEqual(income_events([a, dict(b, gold=4, stage="4-3")]), [])
        self.assertEqual(income_events([a, b, dict(c, t_sec=731)])[1]["source"], "unknown")
        self.assertEqual(income_events([a, dict(b, gold=0, item_count=3)])[0]["net_gold"], -1)
