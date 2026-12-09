"""Conservative bench-sale decisions from visible, independently verified unit data."""
from dataclasses import dataclass


@dataclass(frozen=True)
class ObservedUnit:
    champion: str | None
    star: int | None
    has_items: bool | None


@dataclass(frozen=True)
class SaleObservation:
    frame: int
    stage: str | None
    gold: int | None
    bench: tuple[ObservedUnit | None, ...]
    board: tuple[ObservedUnit | None, ...]
    safe: bool


def known_identity(unit):
    return unit is None or (isinstance(unit, ObservedUnit) and isinstance(unit.champion, str)
                            and bool(unit.champion.strip()))


def bench_sale(bench, board, shop, prices, *, blocked_by, protected):
    """Return the least expensive unprotected singleton when a verified full bench blocks progress."""
    if (blocked_by not in {"buy", "loot"} or protected is None
            or len(bench) != 9 or len(board) != 28 or len(shop) != 5 or len(prices) != 9
            or any(unit is None for unit in bench)
            or not all(known_identity(unit) for unit in (*bench, *board))
            or any(name is not None and (not isinstance(name, str) or not name.strip()) for name in shop)):
        return None
    held = [unit.champion for unit in (*bench, *board) if unit is not None]
    eligible = [i for i, unit in enumerate(bench)
                if type(unit.star) is int and unit.star == 1 and unit.has_items is False
                and type(prices[i]) is int and prices[i] > 0
                and unit.champion not in protected and held.count(unit.champion) == 1 and unit.champion not in shop]
    if not eligible:
        return None
    slot = min(eligible, key=lambda i: (prices[i], i))
    return {"action": "sell", "target": f"bench:{slot}", "saleValue": prices[slot]}


def verify_bench_sale(before, after, plan):
    """Check a particular bench sale using two fresh corroborating post-action frames."""
    if (before.safe is not True or not before.stage or type(before.gold) is not int
            or len(before.bench) != 9 or len(before.board) != 28):
        return "unverified"
    target, value = plan.get("target"), plan.get("saleValue")
    if (not isinstance(target, str) or target not in {f"bench:{i}" for i in range(9)}
            or type(value) is not int or value <= 0):
        return "unverified"
    slot = int(target[-1])
    unit = before.bench[slot]
    if unit is None or not known_identity(unit) or unit.star != 1 or unit.has_items is not False:
        return "unverified"
    expected = before.bench[:slot] + (None,) + before.bench[slot + 1:]
    last, matches = before.frame, 0
    for frame in after:
        if frame.frame <= last or frame.safe is not True or frame.stage != before.stage or frame.board != before.board:
            return "unverified"
        last = frame.frame
        if frame.bench == expected and frame.gold == before.gold + value:
            matches += 1
            if matches == 2:
                return "matches_visible_sale"
        elif frame.bench == before.bench and frame.gold == before.gold and matches == 0:
            continue
        else:
            return "unverified"
    return "waiting"
