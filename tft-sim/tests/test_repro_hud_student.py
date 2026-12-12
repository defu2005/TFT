import hashlib
import json
from pathlib import Path
import sys

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import repro_hud_student as mod  # noqa: E402


def _save_synthetic_checkpoint(path: Path, *, w: np.ndarray | None = None, v: np.ndarray | None = None) -> Path:
    if w is None:
        w = np.zeros((14, 32), dtype=np.float64)
        w[0, 0] = 1.0  # bias -> hidden[0]
        w[1, 1] = 1.0  # gold/50 -> hidden[1]
        w[12, 2] = 1.0  # offer price/5 -> hidden[2]
    if v is None:
        v = np.zeros((32, 26), dtype=np.float64)
        v[0, 0] = 0.05   # hold baseline
        v[0, 1] = 0.50   # roll preferred when legal (free reroll)
        v[1, 2] = 4.00   # level strongly preferred when gold is high (triggers xpClicks batch)
        v[2, 3] = 2.00   # buy highest-price offer when affordable
        v[0, 17] = 5.00  # field_1 preferred when board < level
    np.savez(path, w=w, v=v)
    return path


def test_synthetic_robin_frame_counts_match_inspection_layout():
    from tft_local_vision.inspection_layout import robin_inspection_layout

    frame = mod.render_synthetic_robin_frame(board_count=6, bench_slots=[0, 3, 8])
    assert frame.size == (1920, 1080)
    targets = robin_inspection_layout(frame)["targets"]
    board = sum(k.startswith("hex:") for k in targets)
    bench = sorted(int(k.split(":")[1]) for k in targets if k.startswith("bench:"))
    assert board == 6
    assert bench == [0, 3, 8]


def test_checkpoint_sha256_verification_is_strict_by_default(tmp_path):
    ckpt = _save_synthetic_checkpoint(tmp_path / "dummy.npz")
    manifest = json.loads(mod.DEFAULT_MANIFEST.read_text(encoding="utf-8"))
    expected_sha = manifest["targetCheckpoint"]["sha256"]

    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        mod.load_and_verify_checkpoint(
            ckpt,
            expected_sha256=expected_sha,
            expected_shapes=manifest["targetCheckpoint"]["expectedShapes"],
            allow_unverified=False,
        )

    weights, meta = mod.load_and_verify_checkpoint(
        ckpt,
        expected_sha256=expected_sha,
        expected_shapes=manifest["targetCheckpoint"]["expectedShapes"],
        allow_unverified=True,
    )
    assert meta["sha256Verified"] is False
    assert meta["shapeVerified"] is True
    assert meta["sharedOffers"] is True
    assert weights["w"].shape == (14, 32)

    actual_sha = mod.sha256_file(ckpt)
    _, verified_meta = mod.load_and_verify_checkpoint(
        ckpt,
        expected_sha256=actual_sha,
        expected_shapes={"w": [14, 32], "v": [32, 26]},
        allow_unverified=False,
    )
    assert verified_meta["sha256Verified"] is True


def test_image_hud_slice_separates_active_hold_bench_vacancy_xp_batch_and_abstentions(tmp_path):
    # Craft weights where slot 1 missing price causes ambiguity (price 0..7 changes pick between buy_1 and others),
    # while high gold picks level (exercising xpClicks) and bench_vacancy blocks buy_1..5 on 1 gold.
    w = np.zeros((14, 32), dtype=np.float64)
    w[0, 0] = 1.0
    w[1, 2] = 2.0  # gold/50 -> triggers level on rich econ
    w[12, 1] = 2.0  # offer price sensitivity -> price sweep flips buy_1 vs others
    v = np.zeros((32, 26), dtype=np.float64)
    v[0, 0] = 0.01   # hold
    v[0, 1] = 0.20   # roll
    v[2, 2] = 5.00   # level on high gold
    v[1, 3] = 4.00   # buy highest-priced slot
    v[0, 17] = 6.00  # field_1 when board < level
    ckpt = _save_synthetic_checkpoint(tmp_path / "ambig.npz", w=w, v=v)

    manifest = json.loads(mod.DEFAULT_MANIFEST.read_text(encoding="utf-8"))
    weights, _ = mod.load_and_verify_checkpoint(ckpt, expected_sha256=None, allow_unverified=True)
    image_slice = mod.run_image_hud_slice(manifest, weights)
    by_id = {c["id"]: c for c in image_slice["cases"]}

    assert image_slice["executionPath"] == "propose_hud_image.frame_proposal"
    assert image_slice["total"] == 12
    assert by_id["open_slot_planning"]["outcomeKind"] == "proposal_action"
    assert by_id["open_slot_planning"]["proposal"] == "field_1"
    assert by_id["open_slot_planning"]["planXpBatch"] is False
    assert by_id["open_slot_planning"]["benchVacancyUsed"] is False

    assert by_id["full_board_rich_econ_xp_batch"]["planXpBatch"] is True
    assert by_id["full_board_rich_econ_xp_batch"]["proposal"] == "level"
    assert by_id["full_board_rich_econ_xp_batch"]["xpClicks"] == 3

    assert by_id["active_hold_zero_gold"]["outcomeKind"] == "proposal_hold"
    assert by_id["active_hold_zero_gold"]["proposal"] == "hold"

    assert by_id["bench_vacancy_blocks_buy"]["benchVacancyUsed"] is True
    assert len(by_id["bench_vacancy_blocks_buy"]["benchReferenceSha256s"]) == 1
    assert by_id["bench_vacancy_blocks_buy"]["verifiedEmptyBenchSlots"] == []
    assert by_id["bench_vacancy_blocks_buy"]["outcomeKind"] == "proposal_hold"
    assert by_id["bench_vacancy_blocks_buy"]["proposal"] == "hold"

    assert by_id["single_unknown_price_slot1"]["outcomeKind"] == "abstain_ambiguous"
    assert by_id["single_unknown_price_slot1"]["proposal"] is None
    assert by_id["single_unknown_price_slot1"]["missing"] is None

    assert by_id["abstain_missing_hud_undetected"]["outcomeKind"] == "abstain_missing"
    assert by_id["abstain_missing_hud_undetected"]["missing"] == "standard Set 19 shop"
    assert by_id["abstain_missing_two_unknown_prices"]["outcomeKind"] == "abstain_missing"
    assert by_id["abstain_missing_economy"]["outcomeKind"] == "abstain_missing"

    # Shared-offer permutation invariance: both shop permutations pick the same champion (viego, cost 4).
    perm_a_slot = int(by_id["shop_perm_a"]["proposal"].split("_")[1]) - 1
    perm_b_slot = int(by_id["shop_perm_b"]["proposal"].split("_")[1]) - 1
    manifest_by_id = {c["id"]: c for c in manifest["imageHudCases"]}
    assert manifest_by_id["shop_perm_a"]["hud"]["shopSlots"][perm_a_slot]["id"] == "viego"
    assert manifest_by_id["shop_perm_b"]["hud"]["shopSlots"][perm_b_slot]["id"] == "viego"


def test_robin_vod_slice_and_reference_roundtrip_cli(tmp_path, capsys):
    ckpt = _save_synthetic_checkpoint(tmp_path / "student.npz")
    ref_path = tmp_path / "ref.json"
    out_path = tmp_path / "report.json"

    rc = mod.main([
        "--checkpoint", str(ckpt),
        "--allow-unverified-checkpoint",
        "--write-reference", str(ref_path),
        "--output", str(out_path),
    ])
    assert rc == 0
    report = json.loads(out_path.read_text(encoding="utf-8"))
    assert report["slices"]["image_hud"]["executionPath"] == "propose_hud_image.frame_proposal"
    assert report["slices"]["robin_vod"]["executionPath"] == "hud_policy.hud_input_only"
    assert report["slices"]["robin_vod"]["total"] == 7
    assert len(report["inferenceCodeSha256s"]) == 3
    assert len(report["historicalUnreproducibleRecords"]) >= 2

    # Reference verification passes on identical checkpoint.
    capsys.readouterr()
    rc_ok = mod.main([
        "--checkpoint", str(ckpt),
        "--allow-unverified-checkpoint",
        "--reference", str(ref_path),
    ])
    assert rc_ok == 0
    verified = json.loads(capsys.readouterr().out)
    assert verified["referenceVerification"]["passed"] is True
    assert verified["referenceVerification"]["mismatchCount"] == 0
    assert verified["referenceVerification"]["requiredSlices"] == ["image_hud", "robin_vod"]
    assert verified["referenceVerification"]["verifiedSlices"] == ["image_hud", "robin_vod"]
    assert verified["referenceVerification"]["verifiedCaseCount"] == 19

    # Mutating a weight causes reference verification to fail cleanly with exit code 2.
    alt_w = np.zeros((14, 32), dtype=np.float64)
    alt_v = np.zeros((32, 26), dtype=np.float64)
    alt_ckpt = _save_synthetic_checkpoint(tmp_path / "alt.npz", w=alt_w, v=alt_v)
    rc_fail = mod.main([
        "--checkpoint", str(alt_ckpt),
        "--allow-unverified-checkpoint",
        "--reference", str(ref_path),
    ])
    assert rc_fail == 2
    failed = json.loads(capsys.readouterr().out)
    assert failed["referenceVerification"]["passed"] is False
    assert failed["referenceVerification"]["mismatchCount"] >= 1


def test_reference_rejects_empty_or_incomplete_slices_and_metadata_tampering(tmp_path, capsys):
    ckpt = _save_synthetic_checkpoint(tmp_path / "student.npz")
    ref_path = tmp_path / "valid_ref.json"
    assert mod.main([
        "--checkpoint", str(ckpt),
        "--allow-unverified-checkpoint",
        "--write-reference", str(ref_path),
    ]) == 0
    capsys.readouterr()
    base_ref = json.loads(ref_path.read_text(encoding="utf-8"))

    # 1. Same checkpoint/manifest hashes, but slices replaced with {} must fail.
    empty_slices_ref = tmp_path / "empty_slices_ref.json"
    empty_slices_ref.write_text(json.dumps({**base_ref, "slices": {}}), encoding="utf-8")
    rc = mod.main([
        "--checkpoint", str(ckpt),
        "--allow-unverified-checkpoint",
        "--reference", str(empty_slices_ref),
    ])
    assert rc == 2
    out = json.loads(capsys.readouterr().out)["referenceVerification"]
    assert out["passed"] is False
    assert out["verifiedCaseCount"] == 0
    assert any("non-empty object" in msg for msg in out["mismatches"])
    assert any("Missing required slice in reference: image_hud" in msg for msg in out["mismatches"])
    assert any("Missing required slice in reference: robin_vod" in msg for msg in out["mismatches"])

    # 2. Missing one required slice (robin_vod dropped under default --mode all) must fail.
    missing_slice_ref = tmp_path / "missing_vod_ref.json"
    missing_slice_ref.write_text(
        json.dumps({**base_ref, "slices": {"image_hud": base_ref["slices"]["image_hud"]}}),
        encoding="utf-8",
    )
    rc = mod.main([
        "--checkpoint", str(ckpt),
        "--allow-unverified-checkpoint",
        "--reference", str(missing_slice_ref),
    ])
    assert rc == 2
    out = json.loads(capsys.readouterr().out)["referenceVerification"]
    assert out["passed"] is False
    assert any("Missing required slice in reference: robin_vod" in msg for msg in out["mismatches"])

    # 3. Truncated case list (case count mismatch) must fail.
    short_cases = json.loads(json.dumps(base_ref))
    short_cases["slices"]["image_hud"]["cases"] = short_cases["slices"]["image_hud"]["cases"][:-1]
    short_ref = tmp_path / "short_cases_ref.json"
    short_ref.write_text(json.dumps(short_cases), encoding="utf-8")
    rc = mod.main([
        "--checkpoint", str(ckpt),
        "--allow-unverified-checkpoint",
        "--reference", str(short_ref),
    ])
    assert rc == 2
    out = json.loads(capsys.readouterr().out)["referenceVerification"]
    assert out["passed"] is False
    assert any("case count mismatch" in msg for msg in out["mismatches"])

    # 4. Empty cases list must fail.
    empty_cases = json.loads(json.dumps(base_ref))
    empty_cases["slices"]["robin_vod"]["cases"] = []
    empty_cases_ref = tmp_path / "empty_cases_ref.json"
    empty_cases_ref.write_text(json.dumps(empty_cases), encoding="utf-8")
    rc = mod.main([
        "--checkpoint", str(ckpt),
        "--allow-unverified-checkpoint",
        "--reference", str(empty_cases_ref),
    ])
    assert rc == 2
    out = json.loads(capsys.readouterr().out)["referenceVerification"]
    assert out["passed"] is False
    assert any("must be a non-empty list" in msg for msg in out["mismatches"])

    # 5. Tampered outcomeCounts or emptied inferenceCodeSha256s must fail.
    tampered = json.loads(json.dumps(base_ref))
    tampered["inferenceCodeSha256s"] = {}
    tampered["slices"]["robin_vod"]["outcomeCounts"]["proposal_hold"] += 1
    tampered_ref = tmp_path / "tampered_ref.json"
    tampered_ref.write_text(json.dumps(tampered), encoding="utf-8")
    rc = mod.main([
        "--checkpoint", str(ckpt),
        "--allow-unverified-checkpoint",
        "--reference", str(tampered_ref),
    ])
    assert rc == 2
    out = json.loads(capsys.readouterr().out)["referenceVerification"]
    assert out["passed"] is False
    assert any("Inference code SHA-256 mismatch" in msg for msg in out["mismatches"])
    assert any("outcomeCounts mismatch" in msg for msg in out["mismatches"])


def test_local_frames_manifest_supports_live_normal_flags_and_union_bench(tmp_path, capsys):
    ckpt = _save_synthetic_checkpoint(tmp_path / "student.npz")

    empty_ref_a = tmp_path / "empty_bench_a.png"
    empty_ref_b = tmp_path / "empty_bench_b.png"
    mod.render_synthetic_robin_frame(board_count=0, bench_slots=[]).save(empty_ref_a)
    mod.render_synthetic_robin_frame(board_count=0, bench_slots=[]).save(empty_ref_b)

    # Frame 1: occupied bench floors on 1 gold -> BenchVacancy blocks buy and yields active hold.
    frame_hold = mod.render_synthetic_robin_frame(board_count=4, bench_slots=[], bench_floor_occupied=True)
    img_hold = tmp_path / "hold.png"
    frame_hold.save(img_hold)
    sha_hold = hashlib.sha256(img_hold.read_bytes()).hexdigest()
    hud_hold = tmp_path / "hold.hud.json"
    hud_hold.write_text(
        json.dumps({
            "source": "image",
            "imageSha256": sha_hold,
            "set": 19,
            "hudDetected": True,
            "gold": 1,
            "hp": 90,
            "level": 4,
            "xp": {"current": 2, "needed": 10},
            "rerollPrice": 2,
            "shopSlots": [{"id": "elise", "price": 1}] * 5,
        }),
        encoding="utf-8",
    )

    # Frame 2: rich econ with --plan-xp-batch -> emits xpClicks.
    frame_xp = mod.render_synthetic_robin_frame(board_count=5, bench_slots=[0])
    img_xp = tmp_path / "xp.png"
    frame_xp.save(img_xp)
    sha_xp = hashlib.sha256(img_xp.read_bytes()).hexdigest()
    hud_xp = tmp_path / "xp.hud.json"
    hud_xp.write_text(
        json.dumps({
            "source": "image",
            "imageSha256": sha_xp,
            "set": 19,
            "hudDetected": True,
            "gold": 48,
            "hp": 84,
            "level": 5,
            "xp": {"current": 8, "needed": 20},
            "rerollPrice": 2,
            "xpPrice": 4,
            "shopSlots": [{"id": "elise", "price": 1}] * 5,
        }),
        encoding="utf-8",
    )

    frames_manifest = tmp_path / "frames.json"
    frames_manifest.write_text(
        json.dumps({
            "frames": [
                {"id": "local_bench_block", "image": "hold.png", "hud": "hold.hud.json"},
                {"id": "local_xp_batch", "image": "xp.png", "hud": "xp.hud.json"},
            ]
        }),
        encoding="utf-8",
    )

    rc = mod.main([
        "--checkpoint", str(ckpt),
        "--allow-unverified-checkpoint",
        "--mode", "image_hud",
        "--frames-manifest", str(frames_manifest),
        "--plan-xp-batch",
        "--empty-bench-reference", str(empty_ref_a),
        "--empty-bench-reference", str(empty_ref_b),
    ])
    assert rc == 0
    report = json.loads(capsys.readouterr().out)
    local_slice = report["slices"]["local_frames"]
    assert local_slice["executionPath"] == "propose_hud_image.frame_proposal"
    assert local_slice["defaultPlanXpBatch"] is True
    assert len(local_slice["defaultBenchReferenceSha256s"]) == 2

    by_id = {c["id"]: c for c in local_slice["cases"]}
    assert by_id["local_bench_block"]["benchVacancyUsed"] is True
    assert by_id["local_bench_block"]["verifiedEmptyBenchSlots"] == []
    assert by_id["local_bench_block"]["outcomeKind"] == "proposal_hold"
    assert by_id["local_bench_block"]["proposal"] == "hold"

    assert by_id["local_xp_batch"]["planXpBatch"] is True
    assert by_id["local_xp_batch"]["proposal"] == "level"
    assert by_id["local_xp_batch"]["xpClicks"] == 3
    assert len(by_id["local_xp_batch"]["verifiedEmptyBenchSlots"]) == 8
