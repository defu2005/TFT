"""Set 19 HUD OCR preprocessing, lexicon disambiguation, and field post-processing."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path
import re
from typing import Any

try:
    from PIL import Image, ImageChops, ImageOps, ImageStat

    HAS_PIL = True
except ModuleNotFoundError as exc:
    if exc.name and exc.name.split(".")[0] != "PIL":
        raise
    Image = None  # type: ignore[assignment]
    ImageChops = None  # type: ignore[assignment]
    ImageOps = None  # type: ignore[assignment]
    ImageStat = None  # type: ignore[assignment]
    HAS_PIL = False


DEFAULT_LEXICON_PATH = (
    Path(__file__).resolve().parents[3] / "contracts" / "lexicons" / "set19" / "19.1b.json"
)
STRICT_DIGITS_RE = re.compile(r"^\s*([0-9]+)\s*$")
STAGE_RE = re.compile(r"(?<!\d)([1-9])\s*[-.:/_]\s*([1-7])(?!\d)")
LEVEL_PREFIX_RE = re.compile(r"^\s*(?:lvl?|level)\s*[:.]?\s*([0-9]+)\s*$", re.IGNORECASE)
SHOP_EDGE_NOISE_RE = re.compile(r"^[\W_0-9]+|[\W_0-9]+$")


def normalize_lexicon_token(text: object) -> str:
    """Fold champion / OCR text to ASCII lowercase alphanumerics."""
    if text is None:
        return ""
    return re.sub(r"[^a-z0-9]+", "", str(text).casefold())


def _damerau_levenshtein(a: str, b: str) -> int:
    """Compute bounded Optimal String Alignment distance between two short strings."""
    if a == b:
        return 0
    la, lb = len(a), len(b)
    if la == 0:
        return lb
    if lb == 0:
        return la
    prev2 = list(range(lb + 1))
    prev1 = list(range(lb + 1))
    curr = [0] * (lb + 1)
    for i in range(1, la + 1):
        curr[0] = i
        ca = a[i - 1]
        for j in range(1, lb + 1):
            cb = b[j - 1]
            cost = 0 if ca == cb else 1
            best = min(
                prev1[j] + 1,
                curr[j - 1] + 1,
                prev1[j - 1] + cost,
            )
            if i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                transposition = prev2[j - 2] + 1
                if transposition < best:
                    best = transposition
            curr[j] = best
        prev2, prev1, curr = prev1, curr, prev2
    return prev1[lb]


@dataclass(frozen=True)
class ChampionEntry:
    champion_id: str
    name: str
    cost: int | None
    aliases: tuple[str, ...]


@dataclass(frozen=True)
class ShopResolution:
    status: str  # "observed" | "ambiguous" | "empty" | "unknown"
    champion_id: str | None
    display_name: str | None
    ambiguous_candidates: tuple[str, ...] = ()
    edit_distance: int | None = None
    reason: str | None = None


@dataclass(frozen=True)
class FieldPostprocessResult:
    field_kind: str
    status: str  # "observed" | "ambiguous" | "empty" | "unknown"
    value: Any
    confidence: int
    raw_text: str
    empty: bool = False
    ambiguous_candidates: tuple[str, ...] = ()
    reason: str | None = None


class Set19Lexicon:
    """Indexed Set 19 champion lexicon preserving ambiguous aliases without guessing."""

    def __init__(
        self,
        champions: dict[str, ChampionEntry],
        exact_tokens: dict[str, str],
        ambiguous_aliases: dict[str, tuple[str, ...]],
    ) -> None:
        self.champions = champions
        self.exact_tokens = exact_tokens
        self.ambiguous_aliases = ambiguous_aliases
        # Sorted unique keys including ambiguous base aliases so fuzzy matching detects ties safely.
        self._all_keys: tuple[str, ...] = tuple(
            sorted(set(exact_tokens.keys()) | set(ambiguous_aliases.keys()))
        )

    @classmethod
    def from_json_dict(cls, payload: dict[str, Any]) -> "Set19Lexicon":
        raw_champions = payload.get("champions")
        if not isinstance(raw_champions, list) or not raw_champions:
            raise ValueError("Set 19 lexicon JSON must include a non-empty 'champions' list.")

        raw_ambiguous = payload.get("ambiguous_aliases") or {}
        if not isinstance(raw_ambiguous, dict):
            raise ValueError("'ambiguous_aliases' must be a JSON object.")

        ambiguous_aliases: dict[str, tuple[str, ...]] = {}
        for alias_key, targets in raw_ambiguous.items():
            norm_key = normalize_lexicon_token(alias_key)
            if not norm_key or not isinstance(targets, list) or len(targets) < 2:
                continue
            ambiguous_aliases[norm_key] = tuple(str(t) for t in targets if str(t).strip())

        champions: dict[str, ChampionEntry] = {}
        token_targets: dict[str, set[str]] = {}
        for item in raw_champions:
            if not isinstance(item, dict):
                raise ValueError("Each champion entry must be an object.")
            cid = str(item.get("id") or "").strip()
            name = str(item.get("name") or "").strip()
            if not cid or not name:
                raise ValueError(f"Champion entry missing id or name: {item!r}")
            raw_aliases = item.get("aliases") or []
            aliases = tuple(str(a).strip() for a in raw_aliases if str(a).strip())
            cost_val = item.get("cost")
            cost = int(cost_val) if isinstance(cost_val, int) and not isinstance(cost_val, bool) else None
            champions[cid] = ChampionEntry(champion_id=cid, name=name, cost=cost, aliases=aliases)

            for raw_surface in (cid, name, *aliases):
                tok = normalize_lexicon_token(raw_surface)
                if not tok or tok in ambiguous_aliases:
                    continue
                token_targets.setdefault(tok, set()).add(cid)

        exact_tokens: dict[str, str] = {}
        for tok, cids in token_targets.items():
            if len(cids) == 1:
                exact_tokens[tok] = next(iter(cids))
            else:
                ambiguous_aliases[tok] = tuple(sorted(cids))

        return cls(champions=champions, exact_tokens=exact_tokens, ambiguous_aliases=ambiguous_aliases)

    @classmethod
    def load(cls, path: Path | None = None) -> "Set19Lexicon":
        target = DEFAULT_LEXICON_PATH if path is None else Path(path)
        if not target.is_file():
            raise FileNotFoundError(f"Set 19 lexicon not found: {target}")
        payload = json.loads(target.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise ValueError(f"Lexicon JSON must be an object: {target}")
        return cls.from_json_dict(payload)


def disambiguate_champion(
    ocr_text: object,
    lexicon: Set19Lexicon,
    *,
    max_distance: int = 2,
) -> ShopResolution:
    """Resolve noisy OCR shop text against Set 19 lexicon without guessing ambiguous aliases."""
    raw = str(ocr_text or "").strip()
    norm_raw = normalize_lexicon_token(raw)
    if norm_raw in lexicon.ambiguous_aliases:
        return ShopResolution(
            status="ambiguous",
            champion_id=None,
            display_name=None,
            ambiguous_candidates=lexicon.ambiguous_aliases[norm_raw],
            edit_distance=0,
            reason="ambiguous_alias",
        )
    if norm_raw in lexicon.exact_tokens:
        cid = lexicon.exact_tokens[norm_raw]
        champ = lexicon.champions[cid]
        return ShopResolution(
            status="observed",
            champion_id=cid,
            display_name=champ.name,
            edit_distance=0,
        )

    cleaned = SHOP_EDGE_NOISE_RE.sub("", raw).strip()
    norm = normalize_lexicon_token(cleaned or raw)
    if not norm:
        return ShopResolution(status="unknown", champion_id=None, display_name=None, reason="empty_token")

    if norm in lexicon.ambiguous_aliases:
        candidates = lexicon.ambiguous_aliases[norm]
        return ShopResolution(
            status="ambiguous",
            champion_id=None,
            display_name=None,
            ambiguous_candidates=candidates,
            edit_distance=0,
            reason="ambiguous_alias",
        )

    if norm in lexicon.exact_tokens:
        cid = lexicon.exact_tokens[norm]
        champ = lexicon.champions[cid]
        return ShopResolution(
            status="observed",
            champion_id=cid,
            display_name=champ.name,
            edit_distance=0,
        )

    if len(norm) < 3 or max_distance <= 0:
        return ShopResolution(status="unknown", champion_id=None, display_name=None, reason="no_exact_match")

    allowed_dist = 1 if len(norm) <= 6 else min(2, max_distance)
    best_dist = allowed_dist + 1
    best_keys: list[str] = []
    for key in lexicon._all_keys:
        if abs(len(key) - len(norm)) > allowed_dist:
            continue
        dist = _damerau_levenshtein(norm, key)
        if dist > allowed_dist:
            continue
        # Guard against high-relative-error false positives on short 4-char names (e.g. Ahri vs Amri/Azir).
        max_len = max(len(key), len(norm))
        if dist / max_len > 0.25:
            continue
        if dist < best_dist:
            best_dist = dist
            best_keys = [key]
        elif dist == best_dist:
            best_keys.append(key)

    if not best_keys:
        return ShopResolution(status="unknown", champion_id=None, display_name=None, reason="no_fuzzy_match")

    matched_cids: set[str] = set()
    ambig_candidates: set[str] = set()
    for key in best_keys:
        if key in lexicon.ambiguous_aliases:
            ambig_candidates.update(lexicon.ambiguous_aliases[key])
        elif key in lexicon.exact_tokens:
            matched_cids.add(lexicon.exact_tokens[key])

    if ambig_candidates or len(matched_cids) != 1:
        candidates = tuple(sorted(matched_cids | ambig_candidates))
        return ShopResolution(
            status="ambiguous",
            champion_id=None,
            display_name=None,
            ambiguous_candidates=candidates,
            edit_distance=best_dist,
            reason="ambiguous_fuzzy_match",
        )

    cid = next(iter(matched_cids))
    champ = lexicon.champions[cid]
    return ShopResolution(
        status="observed",
        champion_id=cid,
        display_name=champ.name,
        edit_distance=best_dist,
    )


def is_empty_crop(
    im: Any,
    *,
    max_stddev: float = 9.0,
    max_bright_mean: float = 48.0,
    max_range: int = 24,
    max_luma_peak: int = 52,
) -> bool:
    """Detect visually uniform empty shop slots while rejecting sparse low-contrast occupied text."""
    if not HAS_PIL:
        raise RuntimeError("Pillow is required for is_empty_crop.")
    gray = ImageOps.grayscale(im)
    stat = ImageStat.Stat(gray)
    mean_luma = float(stat.mean[0])
    stddev_luma = float(stat.stddev[0])
    min_luma, max_luma = gray.getextrema()
    return (
        stddev_luma <= max_stddev
        and mean_luma <= max_bright_mean
        and (int(max_luma) - int(min_luma)) <= max_range
        and int(max_luma) <= max_luma_peak
    )


def preprocess_dark_crop(im: Any, field_kind: str) -> Any:
    """Upscale and binarize dark-mode TFT HUD crops into crisp black-on-white bitmaps."""
    if not HAS_PIL:
        raise RuntimeError("Pillow is required for preprocess_dark_crop.")
    rgb = im.convert("RGB")
    width, height = rgb.size
    if width < 1 or height < 1:
        raise ValueError("Crop image must have positive dimensions.")

    target_height = 48 if field_kind in ("gold", "level", "stage") else 44
    scale = max(2, min(4, math.ceil(target_height / height)))
    upscaled = rgb.resize((width * scale, height * scale), Image.Resampling.BICUBIC)

    if field_kind == "gold":
        # Suppress golden coin glow/colored border artifacts before thresholding.
        red, green, blue = upscaled.split()
        channel = ImageChops.darker(green, blue)
        gray = ImageOps.autocontrast(channel)
        threshold = 175
    elif field_kind in ("level", "stage"):
        gray = ImageOps.autocontrast(ImageOps.grayscale(upscaled))
        threshold = 160
    else:
        # Shop slot titles sit on dark-mode banners with rarity tint along borders.
        red, green, blue = upscaled.split()
        neutral = ImageChops.lighter(green, ImageChops.darker(red, blue))
        gray = ImageOps.autocontrast(neutral)
        threshold = 165

    binary = gray.point(lambda value: 0 if value >= threshold else 255, mode="1").convert("L")
    return ImageOps.expand(binary, border=16, fill=255)


def clamp_confidence(confidence: object) -> int:
    """Clamp confidence score into integer [0, 100], mapping non-finite/negative to 0."""
    if isinstance(confidence, bool) or confidence is None:
        return 0
    try:
        val = float(confidence)
    except (TypeError, ValueError):
        return 0
    if not math.isfinite(val) or val < 0:
        return 0
    return max(0, min(100, int(round(val))))


def postprocess_field(
    field_kind: str,
    ocr_text: object,
    confidence: object,
    *,
    min_confidence: int = 75,
    is_empty: bool = False,
    lexicon: Set19Lexicon | None = None,
) -> FieldPostprocessResult:
    """Post-process a single HUD OCR prediction while strictly preserving unknown != 0."""
    norm_kind = field_kind.strip().lower()
    raw = "" if ocr_text is None else str(ocr_text).strip()
    conf = clamp_confidence(confidence)

    if norm_kind == "gold":
        if conf < min_confidence:
            return FieldPostprocessResult(
                field_kind=norm_kind,
                status="unknown",
                value=None,
                confidence=conf,
                raw_text=raw,
                reason="below_threshold",
            )
        match = STRICT_DIGITS_RE.fullmatch(raw)
        if not match:
            return FieldPostprocessResult(
                field_kind=norm_kind,
                status="unknown",
                value=None,
                confidence=conf,
                raw_text=raw,
                reason="non_digit_gold",
            )
        val = int(match.group(1))
        if val < 0:
            return FieldPostprocessResult(
                field_kind=norm_kind,
                status="unknown",
                value=None,
                confidence=conf,
                raw_text=raw,
                reason="out_of_range_gold",
            )
        return FieldPostprocessResult(
            field_kind=norm_kind,
            status="observed",
            value=val,
            confidence=conf,
            raw_text=raw,
        )

    if norm_kind == "level":
        if conf < min_confidence:
            return FieldPostprocessResult(
                field_kind=norm_kind,
                status="unknown",
                value=None,
                confidence=conf,
                raw_text=raw,
                reason="below_threshold",
            )
        match = STRICT_DIGITS_RE.fullmatch(raw) or LEVEL_PREFIX_RE.fullmatch(raw)
        if not match:
            return FieldPostprocessResult(
                field_kind=norm_kind,
                status="unknown",
                value=None,
                confidence=conf,
                raw_text=raw,
                reason="non_digit_level",
            )
        val = int(match.group(1))
        if val < 1 or val > 10:
            return FieldPostprocessResult(
                field_kind=norm_kind,
                status="unknown",
                value=None,
                confidence=conf,
                raw_text=raw,
                reason="out_of_range_level",
            )
        return FieldPostprocessResult(
            field_kind=norm_kind,
            status="observed",
            value=val,
            confidence=conf,
            raw_text=raw,
        )

    if norm_kind == "stage":
        if conf < min_confidence:
            return FieldPostprocessResult(
                field_kind=norm_kind,
                status="unknown",
                value=None,
                confidence=conf,
                raw_text=raw,
                reason="below_threshold",
            )
        match = STAGE_RE.search(raw)
        if not match:
            return FieldPostprocessResult(
                field_kind=norm_kind,
                status="unknown",
                value=None,
                confidence=conf,
                raw_text=raw,
                reason="invalid_stage",
            )
        return FieldPostprocessResult(
            field_kind=norm_kind,
            status="observed",
            value=f"{match.group(1)}-{match.group(2)}",
            confidence=conf,
            raw_text=raw,
        )

    if norm_kind.startswith("shop_slot_"):
        if is_empty and not raw:
            return FieldPostprocessResult(
                field_kind=norm_kind,
                status="empty",
                value="empty",
                confidence=0,
                raw_text=raw,
                empty=True,
                reason="empty_slot_detected",
            )
        if not raw or conf < min_confidence:
            return FieldPostprocessResult(
                field_kind=norm_kind,
                status="unknown",
                value=None,
                confidence=conf,
                raw_text=raw,
                reason="below_threshold" if raw else "empty_without_empty_crop",
            )
        if lexicon is not None:
            resolved = disambiguate_champion(raw, lexicon)
            if resolved.status == "observed":
                return FieldPostprocessResult(
                    field_kind=norm_kind,
                    status="observed",
                    value=resolved.display_name,
                    confidence=conf,
                    raw_text=raw,
                )
            if resolved.status == "ambiguous":
                return FieldPostprocessResult(
                    field_kind=norm_kind,
                    status="ambiguous",
                    value=None,
                    confidence=conf,
                    raw_text=raw,
                    ambiguous_candidates=resolved.ambiguous_candidates,
                    reason=resolved.reason,
                )
            return FieldPostprocessResult(
                field_kind=norm_kind,
                status="unknown",
                value=None,
                confidence=conf,
                raw_text=raw,
                reason=resolved.reason,
            )
        return FieldPostprocessResult(
            field_kind=norm_kind,
            status="observed",
            value=raw,
            confidence=conf,
            raw_text=raw,
        )

    raise ValueError(f"Unsupported HUD field kind: {field_kind!r}")


def roi_digest(im: Any) -> bytes:
    """Fast collision-resistant digest over exact ROI size, mode, optional P-mode palette, and pixels."""
    hasher = hashlib.blake2b(digest_size=16)
    hasher.update(f"{im.size[0]}x{im.size[1]}:{im.mode}:".encode("ascii"))
    if im.mode == "P":
        hasher.update(bytes(im.getpalette() or []))
        hasher.update(b":")
    hasher.update(im.tobytes())
    return hasher.digest()
