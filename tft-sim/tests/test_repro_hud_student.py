import hashlib
import json
from pathlib import Path
import sys

import numpy as np
from PIL import Image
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
        v[1, 2] = 2.00   # level preferred when gold is high
        v[2, 3] = 3.00   # buy highest-price offer when affordable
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


def test_image_hud_slice_separates_active_hold_and_abstentions(tmp_path):
    # Craft weights where slot 1 missing price causes ambiguity (price 0..7 changes pick between buy_1 and buy_2).
    w = np.zeros((14, 32), dtype=np.float64)
    w[0, 0] = 1.0
    w[12, 1] = 2.0  # offer price sensitivity -> price sweep flips buy_1 vs others
    v = np.zeros((32, 26), dtype=np.float64)
    v[0, 0] = 0.01   # hold
    v[0, 1] = 0.20   # roll
    v[1, 3] = 4.00   # buy highest-priced slot
    v[0, 17] = 6.00  # field_1 when board < level
    ckpt = _save_synthetic_checkpoint(tmp_path / "ambig.npz", w=w, v=v)

    manifest = json.loads(mod.DEFAULT_MANIFEST.read_text(encoding="utf-8"))
    weights, _ = mod.load_and_verify_checkpoint(ckpt, expected_sha256=None, allow_unverified=True)
    image_slice = mod.run_image_hud_slice(manifest, weights)
    by_id = {c["id"]: c for c in image_slice["cases"]}

    assert image_slice["executionPath"] == "propose_hud_image.frame_proposal"
    assert by_id["open_slot_planning"]["outcomeKind"] == "proposal_action"
    assert by_id["open_slot_planning"]["proposal"] == "field_1"
    assert by_id["active_hold_zero_gold"]["outcomeKind"] == "proposal_hold"
    assert by_id["active_hold_zero_gold"]["proposal"] == "hold"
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


def test_local_frames_manifest_enforces_proposal_image_sha256(tmp_path):
    ckpt = _save_synthetic_checkpoint(tmp_path / "student.npz")
    frame = mod.render_synthetic_robin_frame(board_count=4, bench_slots=[0])
    img_path = tmp_path / "sample.png"
    frame.save(img_path)
    img_sha = hashlib.sha256(img_path.read_bytes()).hexdigest()

    hud_path = tmp_path / "sample.hud.json"
    hud_path.write_text(
        json.dumps({
            "source": "image",
            "imageSha256": img_sha,
            "set": 19,
            "hudDetected": True,
            "gold": 0,
            "hp": 90,
            "level": 4,
            "xp": {"current": 2, "needed": 10},
            "rerollPrice": 2,
            "shopSlots": [{"id": "elise", "price": 1}] * 5,
        }),
        encoding="utf-8",
    )
    frames_manifest = tmp_path / "frames.json"
    frames_manifest.write_text(
        json.dumps({"frames": [{"id": "local_hold", "image": "sample.png", "hud": "sample.hud.json"}]}),
        encoding="utf-8",
    )

    weights, _ = mod.load_and_verify_checkpoint(ckpt, expected_sha256=None, allow_unverified=True)
    res = mod.run_local_frames_manifest(frames_manifest, weights)
    assert res["executionPath"] == "propose_hud_image.proposal"
    assert res["total"] == 1
    assert res["cases"][0]["outcomeKind"] == "proposal_hold"
    assert res["cases"][0]["proposal"] == "hold"
    assert res["cases"][0]["imageSha256"] == img_sha
