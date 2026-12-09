from dataclasses import dataclass, field


@dataclass(frozen=True)
class VisibleLootReceipt:
    """An effect independently labeled from one original recording."""

    source_id: str
    transaction_id: str
    target_id: str
    status: str
    gold_delta: int = 0
    spawned_targets: tuple[str, ...] = ()
    gold_effect_id: str | None = None


@dataclass
class LootReplay:
    gold: int
    pending_targets: set[str] = field(default_factory=set)
    resolved_targets: set[str] = field(default_factory=set)
    source_id: str = ""
    receipts: dict[str, VisibleLootReceipt] = field(default_factory=dict)
    credited_effects: set[str] = field(default_factory=set)

    def apply(self, receipt: VisibleLootReceipt) -> bool:
        """Return True when a new confirmed target transition takes effect."""
        if not receipt.source_id or not receipt.transaction_id or not receipt.target_id:
            raise ValueError("Loot receipts need stable source, transaction and target IDs")
        if self.source_id and receipt.source_id != self.source_id:
            raise ValueError("Keep independent recordings in separate replay states")
        if receipt.status not in ("confirmed", "partial", "ambiguous", "unobserved"):
            raise ValueError("Invalid loot receipt status")
        if type(receipt.gold_delta) is not int or receipt.gold_delta < 0:
            raise ValueError("Invalid confirmed gold delta")
        if receipt.status in ("confirmed", "partial") and receipt.gold_delta and not receipt.gold_effect_id:
            raise ValueError("Crediting gold requires an independent effect ID")
        prior = self.receipts.get(receipt.transaction_id)
        if prior is not None:
            if prior != receipt:
                raise ValueError("Conflicting receipts share a transaction ID")
            return False
        self.source_id = receipt.source_id
        self.receipts[receipt.transaction_id] = receipt
        if receipt.status not in ("confirmed", "partial") or receipt.target_id in self.resolved_targets:
            return False
        if receipt.status == "confirmed":
            self.pending_targets.discard(receipt.target_id)
            self.resolved_targets.add(receipt.target_id)
        self.pending_targets.update(set(receipt.spawned_targets) - self.resolved_targets)
        if receipt.gold_delta and receipt.gold_effect_id not in self.credited_effects:
            self.credited_effects.add(receipt.gold_effect_id)
            self.gold += receipt.gold_delta
        return True
