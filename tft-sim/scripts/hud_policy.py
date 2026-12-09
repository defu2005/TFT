"""Features and action selection shared by HUD distillation and replay inference."""
import numpy as np


def uses_shop_pairs(weights):
    # Original checkpoints have 15 inputs. Five slots contribute ten distinct pairs.
    size = weights.shape[0]
    if size not in (15, 25):
        raise ValueError(f"Unsupported HUD checkpoint input width: {size}")
    return size == 25


def hud_input(gold, hp, level, xp, board, bench, prices, identities=None):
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
    if gold >= 2:
        legal.append(1)
    if gold >= 4 and level < 10:
        legal.append(2)
    if bench < 9:
        legal.extend(3+i for i, p in enumerate(prices) if p is not None and p <= gold)
    if board < level:
        legal.extend(range(17, 17+bench))
    return x, legal


def pick(w, v, x, legal):
    scores = np.tanh(np.asarray(x) @ w) @ v
    return max(legal, key=lambda a: scores[a])


def action_name(a):
    if a < 3:
        return ("hold", "roll", "level")[a]
    return f"buy_{a-2}" if a < 8 else f"field_{a-16}"
