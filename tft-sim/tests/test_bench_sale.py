from dataclasses import replace
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from bench_sale import ObservedUnit, SaleObservation, bench_sale, verify_bench_sale


def test_full_bench_only_sells_verified_itemless_unprotected_singleton():
    bench = tuple(ObservedUnit(f"u{i}", 1, False) for i in range(9))
    bench = (replace(bench[0], has_items=None), *bench[1:])
    board = (bench[1],) + (None,) * 27
    shop = (bench[2].champion,) + (None,) * 4
    prices = [1, 1, 1, 1, 2, 2, 2, 2, 2]
    assert bench_sale(bench, board, shop, prices, protected=set(), blocked_by=None) is None
    assert bench_sale(bench, board, shop, prices, protected={"u3"}, blocked_by="loot") == {
        "action": "sell", "target": "bench:4", "saleValue": 2}
    assert bench_sale(bench, board, ("", *shop[1:]), prices, protected=set(), blocked_by="buy") is None


def test_sale_needs_correct_source_exact_gold_and_two_frames_without_round_change():
    bench = tuple(ObservedUnit(f"u{i}", 1, False) for i in range(9))
    before = SaleObservation(20, "3-2", 8, bench, (None,) * 28, True)
    plan = {"target": "bench:4", "saleValue": 2}
    first = replace(before, frame=21, gold=10, bench=bench[:4] + (None,) + bench[5:])
    second = replace(first, frame=22)
    assert verify_bench_sale(before, [first], plan) == "waiting"
    assert verify_bench_sale(before, [first, second], plan) == "matches_visible_sale"
    assert verify_bench_sale(before, [first, first], plan) == "unverified"
    assert verify_bench_sale(before, [first, replace(second, stage="3-3")], plan) == "unverified"
    assert verify_bench_sale(before, [first, second], {"target": "hex:4", "saleValue": 2}) == "unverified"
    assert verify_bench_sale(before, [first, second], {**plan, "saleValue": None}) == "unverified"
