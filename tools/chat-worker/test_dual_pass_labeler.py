"""Exercise the VOD promotion gate without uploading video or launching Chrome."""

import asyncio
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile


SCRIPT = Path(__file__).with_name("dual_pass_labeler.py")


def draft(*, pts=1_000_000_000, gold=12, shop="Elise"):
    return {
        "coverage": {"reviewed_frames": 1},
        "timeline": [
            {"pts_ns": pts, "frame": 0, "status": "observed",
             "gold": gold, "level": 4, "stage": "2-1", "shop": [shop]}
        ],
        "events": [{"pts_ns": pts, "frame": 0, "kind": "buy", "champion": shop}],
        "boundary_candidates": [],
    }


class DualPassLabelerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / "out"

    def write(self, name, document):
        path = self.root / name
        path.write_text(json.dumps(document), encoding="utf-8")
        return path

    def invoke(self, first, second, *flags):
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--vod-id", "twitch/123",
             "--pass1", str(self.write("one.json", first)),
             "--pass2", str(self.write("two.json", second)),
             "--out-dir", str(self.out), *flags],
            capture_output=True, text=True, cwd=self.root,
        )
        self.assertTrue(result.stdout, result.stderr)
        return result.returncode, json.loads(result.stdout)

    def assert_no_promotion(self):
        self.assertFalse((self.out / "labels").exists())

    def test_complete_consistent_passes_publish_label_and_receipt(self):
        code, report = self.invoke(draft(), draft(pts=1_025_000_000, shop="DA_Elise19"),
                                   "--strict", "--pts-tolerance-ms", "25")
        self.assertEqual(code, 0)
        self.assertEqual(report["verdict"], "PROMOTE_CANONICAL")
        label = Path(report["canonical_path"])
        receipt = Path(report["receipt_path"])
        self.assertEqual(label.parent, self.out / "labels")
        self.assertEqual(receipt.parent, label.parent)
        canonical = json.loads(label.read_text(encoding="utf-8"))
        self.assertEqual(canonical["timeline"][0]["shop"], ["elise"])
        self.assertEqual(canonical["timeline"][0]["pts_ns"], 1_000_000_000)
        saved = json.loads(receipt.read_text(encoding="utf-8"))
        self.assertEqual(saved["vod_id"], "twitch/123")
        self.assertEqual(saved["verdict"], "PROMOTE_CANONICAL")
        self.assertEqual(saved["canonical_sha256"], hashlib.sha256(label.read_bytes()).hexdigest())
        self.assertEqual({run["name"] for run in saved["runs"]}, {"pass_1", "pass_2"})
        self.assertTrue(all(run["audit"]["valid"] for run in saved["runs"]))

    def test_invalid_or_incomplete_pass_is_rejected_even_without_strict_flag(self):
        bad_enum = draft()
        bad_enum["events"][0]["kind"] = "reroll"
        missing_coverage = draft()
        del missing_coverage["coverage"]
        missing_state = draft()
        missing_state["timeline"] = [{"pts_ns": 1_000_000_000}]
        bad_timestamp = draft()
        bad_timestamp["events"][0]["pts_ns"] = "unknown"
        for bad in (bad_enum, missing_coverage, missing_state, bad_timestamp):
            with self.subTest(bad=bad):
                code, report = self.invoke(draft(), bad)
                self.assertEqual(code, 0)
                self.assertEqual(report["verdict"], "REJECT_INCOMPLETE")
                self.assert_no_promotion()

    def test_correlated_and_single_pass_semantic_failures_are_rejected(self):
        bad = draft()
        bad["timeline"][0]["stage"] = "3-1"
        bad["timeline"].append({"pts_ns": 2_000_000_000, "frame": 1, "status": "observed",
                                "gold": 12, "level": 4, "stage": "2-1", "shop": ["Elise"]})
        for first, second in ((bad, bad), (draft(), bad)):
            with self.subTest(correlated=first is second):
                code, report = self.invoke(first, second, "--strict")
                self.assertEqual(code, 1)
                self.assertEqual(report["verdict"], "REJECT_INCOMPLETE")
                self.assertFalse(report["runs"][1]["sanity_check"]["valid"])
                self.assert_no_promotion()

    def test_malformed_coverage_fields_are_rejected_without_publication(self):
        for fields in ([42], [{"status": "observed"}],
                       [{"field": "gold", "status": "observed"},
                        {"field": "gold", "status": "obscured"}], "gold"):
            with self.subTest(fields=fields):
                malformed = draft()
                malformed["coverage"]["fields"] = fields
                code, report = self.invoke(malformed, draft(), "--strict")
                self.assertEqual(code, 1)
                self.assertEqual(report["verdict"], "REJECT_INCOMPLETE")
                self.assertTrue(report["runs"][0]["audit"]["invariant_errors"])
                self.assert_no_promotion()

    def test_cross_session_normalizations_promote_to_canonical_shape(self):
        first = draft()
        first["coverage"]["fields"] = ["gold", {"field": "shop", "status": "occluded"}]
        first["timeline"][0].update(frame_index=0, view="self", visibility="occluded", xp=[2, 10],
                                    description="occluded prose remains")
        first["timeline"][0].pop("frame")
        first["events"][0] = {"pts_ns": 1_000_000_000, "event_type": "augment_reveal"}

        second = draft(shop="DA_Elise19")
        second["coverage"]["fields"] = {"gold": {"status": "observed"},
                                          "shop": {"status": "obscured"}}
        second["timeline"][0].update(frame=0, view_mode="self", visibility="obscured", xp="2/10")
        second["events"][0] = {"pts_ns": 1_000_000_000, "kind": "augment_reveal"}
        code, report = self.invoke(first, second, "--strict")

        self.assertEqual(code, 0)
        self.assertEqual(report["verdict"], "PROMOTE_CANONICAL")
        canonical = json.loads(Path(report["canonical_path"]).read_text(encoding="utf-8"))
        self.assertEqual(canonical["coverage"]["fields"]["shop"]["status"], "obscured")
        self.assertEqual(canonical["timeline"][0]["xp"], "2/10")
        self.assertEqual(canonical["timeline"][0]["view_mode"], "self")
        self.assertEqual(canonical["timeline"][0]["description"], "occluded prose remains")
        self.assertEqual(canonical["events"][0]["kind"], "augment_reveal")

    def test_non_object_timeline_row_is_rejected_by_draft_inspection(self):
        bad = draft()
        bad["timeline"].append("invalid row")
        code, report = self.invoke(draft(), bad, "--strict")

        self.assertEqual(code, 1)
        self.assertEqual(report["verdict"], "REJECT_INCOMPLETE")
        audit = report["runs"][1]["audit"]
        self.assertFalse(audit["valid"])
        self.assertIn("timeline[1]: expected object", audit["invariant_errors"])
        self.assertNotIn("consistency", report)
        self.assert_no_promotion()

    def test_rejects_two_handles_to_the_same_draft_after_path_swap(self):
        import dual_pass_labeler

        first = self.write("one.json", draft())
        second = self.write("two.json", draft())
        self.assertFalse(first.samefile(second))
        open_path = Path.open

        def open_during_swap(path, *args, **kwargs):
            # Simulate the second path resolving to the first file only at open time.
            return open_path(first if path == second else path, *args, **kwargs)

        with patch.object(Path, "open", new=open_during_swap):
            report = dual_pass_labeler.promote_dual_pass(
                first, second, vod_id="test", out_dir=self.out,
            )

        self.assertEqual(report["verdict"], "REJECT_INCOMPLETE")
        self.assertEqual(report["error"], "two distinct draft files are required")
        self.assert_no_promotion()

    def test_consistency_checks_inspected_bytes_during_draft_swap(self):
        import dual_pass_labeler

        first = self.write("one.json", draft())
        second = self.write("two.json", draft(gold=10))
        original = second.read_bytes()
        check_consistency = dual_pass_labeler.check_consistency.check_consistency
        snapshots = []

        def check_during_swap(paths, tolerance_ns, lexicon_path):
            snapshots.extend(paths)
            second.write_bytes(first.read_bytes())
            try:
                return check_consistency(paths, tolerance_ns, lexicon_path)
            finally:
                second.write_bytes(original)

        with patch.object(dual_pass_labeler.check_consistency, "check_consistency",
                          side_effect=check_during_swap):
            report = dual_pass_labeler.promote_dual_pass(
                first, second, vod_id="test", out_dir=self.out,
            )

        self.assertEqual(report["verdict"], "HOLD_FOR_REVIEW")
        self.assertEqual(report["consistency"]["conflicts"][0]["field"], "gold")
        self.assertEqual(report["consistency"]["pairs"][0]["run_b"], str(second))
        self.assertTrue(all(not path.exists() for path in snapshots))
        self.assert_no_promotion()

    def test_conflicting_gold_and_shop_are_reported_without_promotion(self):
        code, report = self.invoke(draft(), draft(gold=10, shop="Gnar"), "--strict")
        self.assertNotEqual(code, 0)
        self.assertEqual(report["verdict"], "HOLD_FOR_REVIEW")
        conflicts = {row["field"]: (row["run_a_val"], row["run_b_val"])
                     for row in report["consistency"]["conflicts"]}
        self.assertEqual(conflicts, {"gold": (12, 10), "shop": (["elise"], ["gnar"])})
        self.assert_no_promotion()

    def test_empty_runs_are_rejected_in_strict_mode(self):
        empty = {"coverage": {}, "timeline": [], "events": [], "boundary_candidates": []}
        for first, second in ((empty, empty), (draft(), empty)):
            with self.subTest(first=first, second=second):
                code, report = self.invoke(first, second, "--strict")
                self.assertNotEqual(code, 0)
                self.assertEqual(report["verdict"], "REJECT_EMPTY")
                self.assert_no_promotion()

    def test_nonfinite_draft_emits_a_strict_rejection(self):
        bad = draft()
        bad["timeline"][0]["status"] = float("nan")
        code, report = self.invoke(draft(), bad, "--strict")
        self.assertEqual(code, 1)
        self.assertEqual(report["verdict"], "REJECT_INCOMPLETE")
        self.assert_no_promotion()

    def test_rejected_retry_preserves_the_prior_publication(self):
        _, promoted = self.invoke(draft(), draft(), "--strict")
        label = Path(promoted["canonical_path"])
        receipt = Path(promoted["receipt_path"])
        original = (label.read_bytes(), receipt.read_bytes())
        code, rejected = self.invoke(draft(), draft(gold=10), "--strict")
        self.assertEqual(code, 1)
        self.assertEqual(rejected["verdict"], "HOLD_FOR_REVIEW")
        self.assertNotIn("canonical_path", rejected)
        self.assertEqual((label.read_bytes(), receipt.read_bytes()), original)

    def test_zero_tolerance_holds_runs_with_different_timestamps(self):
        _, report = self.invoke(draft(), draft(pts=1_000_000_001), "--pts-tolerance-ms", "0")
        self.assertEqual(report["verdict"], "HOLD_FOR_REVIEW")
        self.assert_no_promotion()

    def test_chat_callback_produces_two_drafts_in_distinct_sessions(self):
        from dual_pass_labeler import label_with_chat_worker
        from pack_skill_bundle import pack_skill_bundle

        bundle, _ = pack_skill_bundle(out_zip=self.root / "tft-vod-vision-0.3.1.zip")
        clip = self.root / "vod.mp4"
        clip.write_bytes(b"mock VOD")
        calls = []

        async def run_chat_pass(request):
            calls.append(request)
            return draft(shop="Elise" if request.name == "pass_1" else "DA_Elise19")

        report = asyncio.run(label_with_chat_worker(
            vod_id="test", bundle=bundle, clip=clip, out_dir=self.out,
            run_chat_pass=run_chat_pass,
        ))
        self.assertEqual(report["verdict"], "PROMOTE_CANONICAL")
        self.assertEqual([request.name for request in calls], ["pass_1", "pass_2"])
        self.assertEqual(len({request.slot.slot_id for request in calls}), 2)
        self.assertTrue(all(request.bundle == bundle for request in calls))
        self.assertTrue(all(request.clip.is_relative_to(request.draft_path.parent) for request in calls))
        self.assertEqual([Path(run["path"]).name for run in report["runs"]],
                         ["pass_1.json", "pass_2.json"])
        self.assertTrue(all(not request.draft_path.parent.exists() for request in calls))

    def test_web_staging_is_cleaned_after_success_and_failure(self):
        import dual_pass_labeler
        from pack_skill_bundle import pack_skill_bundle

        bundle, _ = pack_skill_bundle(out_zip=self.root / "tft-vod-vision-0.3.1.zip")
        clip = self.root / "vod.mp4"
        clip.write_bytes(b"mock VOD")

        for fail in (False, True):
            with self.subTest(fail=fail):
                out_dir = self.out / str(fail)
                staging = []

                async def run_web_passes(pool, requests):
                    root = requests[0].draft_path.parent
                    staging.append(root)
                    self.assertNotIn(out_dir, root.parents)
                    packet_path = root / "packet.zip"
                    request = requests[0]
                    dual_pass_labeler._packet(request.bundle, request.clip, request.job, packet_path)
                    worker_dir = root / "worker"
                    worker_dir.mkdir()
                    with zipfile.ZipFile(packet_path) as packet:
                        packet.extract("input/vod.mp4", worker_dir)
                    (worker_dir / "state.json").write_text(
                        json.dumps({"url": "https://chatgpt.com/c/mock-session"}), encoding="utf-8",
                    )
                    if fail:
                        raise RuntimeError("simulated worker failure")
                    for request in requests:
                        request.draft_path.write_text(json.dumps(draft()), encoding="utf-8")

                with patch.object(dual_pass_labeler, "_run_web_passes", new=run_web_passes):
                    report = asyncio.run(dual_pass_labeler.label_with_chat_worker(
                        vod_id="test", bundle=bundle, clip=clip, out_dir=out_dir,
                    ))

                self.assertEqual(report["verdict"], "HOLD_FOR_REVIEW" if fail else "PROMOTE_CANONICAL")
                self.assertEqual(len(staging), 1)
                self.assertFalse(staging[0].exists())
                self.assertEqual(
                    sorted(path.relative_to(out_dir).as_posix() for path in out_dir.rglob("*")),
                    [] if fail else ["labels", "labels/canonical.json", "labels/promotion_receipt.json"],
                )

    def test_web_packet_contains_validated_staged_inputs_after_source_changes(self):
        import dual_pass_labeler
        from pack_skill_bundle import pack_skill_bundle

        bundle, _ = pack_skill_bundle(out_zip=self.root / "tft-vod-vision-0.3.1.zip")
        clip = self.root / "vod.mp4"
        clip_bytes = b"original VOD"
        clip.write_bytes(clip_bytes)
        job = self.write("vod.json", {
            "source_id": "test", "media_sha256": hashlib.sha256(clip_bytes).hexdigest(),
        })
        job_bytes = job.read_bytes()
        digest = dual_pass_labeler.chat_worker.digest
        digested_paths = []
        staged_paths = []

        def digest_during_source_change(path):
            digested_paths.append(path)
            result = digest(path)
            clip.write_bytes(b"replacement VOD")
            job.write_text("{}", encoding="utf-8")
            return result

        async def run_web_passes(pool, requests):
            request = requests[0]
            staged_paths.extend([request.clip, request.job])
            packet_path = request.draft_path.parent / "packet.zip"
            dual_pass_labeler._packet(request.bundle, request.clip, request.job, packet_path)
            with zipfile.ZipFile(packet_path) as packet:
                packet_clip = packet.read("input/vod.mp4")
                packet_job = packet.read("input/job.json")
            self.assertEqual(packet_clip, clip_bytes)
            self.assertEqual(packet_job, job_bytes)
            self.assertEqual(hashlib.sha256(packet_clip).hexdigest(), json.loads(packet_job)["media_sha256"])
            self.assertEqual(digested_paths, [request.clip])
            self.assertEqual([request.clip, request.job], [requests[1].clip, requests[1].job])
            for path in staged_paths:
                self.assertTrue(path.is_relative_to(request.draft_path.parent))
            for request in requests:
                request.draft_path.write_text(json.dumps(draft()), encoding="utf-8")

        with (patch.object(dual_pass_labeler, "_run_web_passes", new=run_web_passes),
              patch.object(dual_pass_labeler.chat_worker, "digest", side_effect=digest_during_source_change)):
            report = asyncio.run(dual_pass_labeler.label_with_chat_worker(
                vod_id="test", bundle=bundle, job=job, out_dir=self.out,
            ))

        self.assertEqual(report["verdict"], "PROMOTE_CANONICAL")
        self.assertEqual(len(staged_paths), 2)
        self.assertTrue(all(not path.exists() for path in staged_paths))
        self.assertEqual(clip.read_bytes(), b"replacement VOD")
        self.assertEqual(job.read_text(encoding="utf-8"), "{}")

    def test_bundle_with_dot_prefixed_input_is_rejected_before_web_worker(self):
        import dual_pass_labeler
        from pack_skill_bundle import pack_skill_bundle

        bundle, _ = pack_skill_bundle(out_zip=self.root / "tft-vod-vision-0.3.1.zip")
        with zipfile.ZipFile(bundle, "a") as packed:
            packed.writestr("./input/vod.mp4", b"preexisting VOD")
        clip = self.root / "vod.mp4"
        clip.write_bytes(b"mock VOD")

        with patch.object(dual_pass_labeler, "_run_web_passes") as run_web_passes:
            report = asyncio.run(dual_pass_labeler.label_with_chat_worker(
                vod_id="test", bundle=bundle, clip=clip, out_dir=self.out,
            ))

        run_web_passes.assert_not_called()
        self.assertEqual(report["verdict"], "HOLD_FOR_REVIEW")
        self.assertEqual(report["error"], "skill bundle already contains input/ entries")
        self.assert_no_promotion()

    def test_default_bundle_matches_skill_version_and_rejects_mismatched_bundle(self):
        import dual_pass_labeler
        from pack_skill_bundle import pack_skill_bundle

        self.assertEqual(
            dual_pass_labeler.DEFAULT_BUNDLE.name,
            f"tft-vod-vision-{dual_pass_labeler.BUNDLE_VERSION}.zip",
        )
        bundle, _ = pack_skill_bundle(out_zip=self.root / "bad-version.zip")
        with zipfile.ZipFile(bundle, "r") as src:
            items = [(info, src.read(info.filename)) for info in src.infolist()]
        mismatched = f"{dual_pass_labeler.BUNDLE_VERSION}-mismatch"
        with zipfile.ZipFile(bundle, "w", compression=zipfile.ZIP_DEFLATED) as dst:
            for info, data in items:
                if info.filename == "version.json":
                    data = json.dumps({"version": mismatched}).encode("utf-8") + b"\n"
                dst.writestr(info, data)
        clip = self.root / "vod.mp4"
        clip.write_bytes(b"mock VOD")

        with patch.object(dual_pass_labeler, "_run_web_passes") as run_web_passes:
            report = asyncio.run(dual_pass_labeler.label_with_chat_worker(
                vod_id="test", bundle=bundle, clip=clip, out_dir=self.out,
            ))

        run_web_passes.assert_not_called()
        self.assertEqual(report["verdict"], "HOLD_FOR_REVIEW")
        self.assertIn(dual_pass_labeler.BUNDLE_VERSION, report["error"])
        self.assert_no_promotion()


if __name__ == "__main__":
    unittest.main()
