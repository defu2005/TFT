"""Features and action selection shared by HUD distillation and replay inference."""
import numpy as np


def uses_shop_pairs(weights):
    # Original checkpoints have 15 inputs. Five slots contribute ten distinct pairs.
    size = weights.shape[0]
    if size not in (14, 15, 25):
        raise ValueError(f"Unsupported HUD checkpoint input width: {size}")
    return size in (14, 25)


def hud_input(gold, hp, level, xp, board, bench, prices, identities=None, *, shared=False, roll_cost=2):
    x = [1, gold/50, hp/100, level/10, xp/60, board/10, bench/9, (level-board)/10,
         min(gold//10, 5)/5, float(gold >= 14)]
    x.extend(0 if p is None else p/5 for p in prices)
    if identities is not None:
        if len(identities) != 5:
            raise ValueError("Expected five shop identities")
        # Pairwise equality transfers between synthetic and real champion names.
        for i, unit in enumerate(identities):
            x.extend(float(unit is not None and unit == other) for other in identities[i+1:])
    legal = [0]
    if roll_cost is not None and gold >= roll_cost:
        legal.append(1)
    if gold >= 4 and level < 10:
        legal.append(2)
    if bench < 9:
        legal.extend(3+i for i, p in enumerate(prices) if p is not None and p <= gold)
    if board < level:
        legal.extend(range(17, 17+bench))
    if shared:
        if identities is None:
            raise ValueError("Shared offer scorer requires shop identities")
        # Row zero scores global actions. Each other row scores exactly one offer.
        available = [price for price in prices if price is not None]
        context = x[:10] + [len(available)/5, sum(available)/25]
        rows = [context + [0, 0]]
        for unit, price in zip(identities, prices):
            copies = identities.count(unit) if unit is not None else 0
            rows.append(context + [(price or 0)/5, copies/5])
        # Equal item features produce genuine ties. Resolve by ID before slot.
        legal.sort(key=lambda a: (3, str(identities[a-3])) if 3 <= a <= 7 else (a, ""))
        return rows, legal
    return x, legal


def pick(w, v, x, legal):
    scores = np.tanh(np.asarray(x) @ w) @ v
    if scores.ndim == 2:
        scores[0, 3:8] = scores[1:, 3]
        scores = scores[0]
    return max(legal, key=lambda a: scores[a])


def action_name(a):
    if a < 3:
        return ("hold", "roll", "level")[a]
    return f"buy_{a-2}" if a < 8 else f"field_{a-16}"
