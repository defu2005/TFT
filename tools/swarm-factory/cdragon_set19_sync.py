"""Fetch and normalize CommunityDragon TFT set data."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Mapping, Sequence


DEFAULT_CDRAGON_URL = "https://raw.communitydragon.org/latest/cdragon/tft/en_us.json"
DEFAULT_ALLOWED_HOSTS = frozenset({"raw.communitydragon.org", "cdragon-cdn.communitydragon.org"})
CATALOG_SCHEMA = "tft.cdragon.set_catalog.v1"
_MAX_CDRAGON_BYTES = 64 * 1024 * 1024


def _named(value: Any) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _finite_pos_num(value: Any) -> float | int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    fval = float(value)
    if not math.isfinite(fval) or fval <= 0.0:
        return None
    return value


def _records(value: Any) -> list[Mapping[str, Any]]:
    if isinstance(value, Mapping):
        return [item for item in value.values() if isinstance(item, Mapping)]
    if isinstance(value, list):
        return [item for item in value if isinstance(item, Mapping)]
    return []


def _mutator_matches(mutator: Any, mutator_prefix: str) -> bool:
    if not isinstance(mutator, str) or not mutator_prefix:
        return False
    return mutator == mutator_prefix or mutator.startswith(f"{mutator_prefix}_")


def _set_matches(entry: Mapping[str, Any], set_number: int, mutator_prefix: str) -> bool:
    num = entry.get("number")
    valid_num = isinstance(num, int) and not isinstance(num, bool) and num == set_number
    return valid_num or _mutator_matches(entry.get("mutator"), mutator_prefix)


def _prefer_base_set(matches: list[Mapping[str, Any]], mutator_prefix: str) -> Mapping[str, Any]:
    for entry in matches:
        if entry.get("mutator") == mutator_prefix:
            return entry
    return matches[0]


def _select_set(payload: Mapping[str, Any], set_number: int, mutator_prefix: str) -> Mapping[str, Any]:
    sets = payload.get("sets")
    if isinstance(sets, Mapping):
        keyed = sets.get(str(set_number), sets.get(set_number))
        if isinstance(keyed, Mapping) and (
            _set_matches(keyed, set_number, mutator_prefix)
            or (keyed.get("number") is None and keyed.get("mutator") is None and isinstance(keyed.get("champions"), list))
        ):
            return keyed
        candidates = _records(sets)
    else:
        candidates = _records(sets)
    matches = [entry for entry in candidates if _set_matches(entry, set_number, mutator_prefix)]
    if matches:
        return _prefer_base_set(matches, mutator_prefix)
    sd_matches = [entry for entry in _records(payload.get("setData")) if _set_matches(entry, set_number, mutator_prefix)]
    if sd_matches:
        return _prefer_base_set(sd_matches, mutator_prefix)
    raise ValueError(f"CommunityDragon payload has no matching set {set_number} (mutator prefix {mutator_prefix!r})")


def _string_list(value: Any, *, sort: bool = False) -> list[str]:
    if not isinstance(value, (list, tuple)):
        return []
    cleaned = [item.strip() for item in value if isinstance(item, str) and item.strip()]
    if sort:
        return sorted(set(cleaned), key=str.casefold)
    return cleaned


def _canonical_hash(catalog_body: Mapping[str, Any]) -> str:
    canonical = json.dumps(
        catalog_body,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def parse_cdragon_set(
    payload: Mapping[str, Any],
    *,
    set_number: int = 19,
    mutator_prefix: str = "TFTSet19",
    include_non_trait: bool = False,
    source_sha256: str | None = None,
) -> dict[str, Any]:
    """Select and normalize one set from a CDragon English dump."""
    if isinstance(set_number, bool) or not isinstance(set_number, int) or set_number <= 0:
        raise ValueError("set_number must be a positive integer")
    selected = _select_set(payload, set_number, mutator_prefix)
    mutator = _named(selected.get("mutator")) or mutator_prefix
    set_prefix_short = f"TFT{set_number}_"
    set_token_re = re.compile(r"^TFT(?:Set)?(\d+)_")

    champions: list[dict[str, Any]] = []
    champion_traits: dict[str, list[str]] = {}
    for entry in _records(selected.get("champions")):
        api_name = _named(entry.get("apiName"))
        name = _named(entry.get("name"))
        valid_cost = _finite_pos_num(entry.get("cost"))
        if not api_name or not name:
            continue
        traits = _string_list(entry.get("traits"), sort=True)
        if not include_non_trait and (valid_cost is None or not traits):
            continue
        raw_stats = entry.get("stats")
        stats = dict(raw_stats) if isinstance(raw_stats, Mapping) else None
        champions.append({
            "apiName": api_name,
            "name": name,
            "cost": valid_cost,
            "traits": traits,
            "stats": stats,
        })
        if traits or include_non_trait:
            prev = champion_traits.get(name)
            if prev is None or (not prev and traits):
                champion_traits[name] = traits
    champions.sort(key=lambda item: (item["name"].casefold(), item["apiName"].casefold()))
    champion_traits = dict(sorted(champion_traits.items(), key=lambda pair: pair[0].casefold()))

    traits: dict[str, dict[str, Any]] = {}
    for entry in _records(selected.get("traits")):
        api_name = _named(entry.get("apiName"))
        name = _named(entry.get("name"))
        if not api_name or not name:
            continue
        effects = entry.get("effects")
        breakpoints = sorted({
            effect["minUnits"] for effect in effects
            if isinstance(effect, Mapping)
            and isinstance(effect.get("minUnits"), int)
            and not isinstance(effect.get("minUnits"), bool)
            and effect["minUnits"] > 0
        }) if isinstance(effects, list) else []
        traits[name] = {"apiName": api_name, "name": name, "breakpoints": breakpoints}
    traits = dict(sorted(traits.items(), key=lambda pair: pair[0].casefold()))

    items: dict[str, dict[str, Any]] = {}
    augments: dict[str, dict[str, Any]] = {}
    items_by_api_name: dict[str, dict[str, Any]] = {}
    augments_by_api_name: dict[str, dict[str, Any]] = {}
    for entry in _records(payload.get("items")):
        api_name = _named(entry.get("apiName"))
        name = _named(entry.get("name"))
        if not api_name or not name:
            continue
        token_match = set_token_re.match(api_name)
        if token_match is not None and int(token_match.group(1)) != set_number:
            continue
        is_set_item = (
            _mutator_matches(api_name, mutator_prefix)
            or api_name.startswith(set_prefix_short)
            or api_name.startswith("TFT_Item_")
            or api_name.startswith("TFT_Augment_")
        )
        if not is_set_item:
            continue
        is_augment = "Augment" in api_name and "_Item_" not in api_name
        if is_augment:
            raw_desc = entry.get("desc")
            rec = {
                "apiName": api_name,
                "name": name,
                "desc": raw_desc if isinstance(raw_desc, str) else None,
            }
            augments_by_api_name[api_name] = rec
            augments.setdefault(name, rec)
        else:
            raw_comp = entry.get("composition")
            rec = {
                "apiName": api_name,
                "name": name,
                "composition": _string_list(raw_comp) if isinstance(raw_comp, (list, tuple)) else None,
            }
            items_by_api_name[api_name] = rec
            items.setdefault(name, rec)
    items = dict(sorted(items.items(), key=lambda pair: pair[0].casefold()))
    augments = dict(sorted(augments.items(), key=lambda pair: pair[0].casefold()))
    items_by_api_name = dict(sorted(items_by_api_name.items(), key=lambda pair: pair[0].casefold()))
    augments_by_api_name = dict(sorted(augments_by_api_name.items(), key=lambda pair: pair[0].casefold()))

    body = {
        "schema": CATALOG_SCHEMA,
        "set_number": set_number,
        "mutator": mutator,
        "unknown_policy": "unknown != 0",
        "counts": {
            "champions": len(champions),
            "traits": len(traits),
            "items": len(items),
            "augments": len(augments),
        },
        "champion_traits": champion_traits,
        "champions": champions,
        "traits": traits,
        "items": items,
        "augments": augments,
        "items_by_api_name": items_by_api_name,
        "augments_by_api_name": augments_by_api_name,
    }
    catalog_sha = _canonical_hash(body)
    effective_source_sha = source_sha256 if source_sha256 is not None else _canonical_hash(payload)
    return {
        **body,
        "source_sha256": effective_source_sha,
        "catalog_sha256": catalog_sha,
    }


def _validate_https_host(url: str, allowed_hosts: frozenset[str]) -> str:
    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").casefold()
    if parsed.scheme.casefold() != "https" or not host or host not in allowed_hosts:
        raise ValueError(f"CommunityDragon URL must use https:// on an allowed host {sorted(allowed_hosts)}, got {url!r}")
    return host


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    def __init__(self, allowed_hosts: frozenset[str]) -> None:
        self._allowed_hosts = allowed_hosts

    def redirect_request(self, req: urllib.request.Request, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> urllib.request.Request | None:
        _validate_https_host(newurl, self._allowed_hosts)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_cdragon_json(
    url: str = DEFAULT_CDRAGON_URL,
    *,
    timeout_s: float = 30.0,
    expected_sha256: str | None = None,
    allowed_hosts: frozenset[str] = DEFAULT_ALLOWED_HOSTS,
) -> tuple[dict[str, Any], str]:
    """Fetch a CDragon JSON document over HTTPS and return its raw-byte SHA-256."""
    _validate_https_host(url, allowed_hosts)
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; TFTCoachCDragonSync/1.0)",
            "Accept": "application/json",
        },
    )
    opener = urllib.request.build_opener(_SafeRedirectHandler(allowed_hosts))
    try:
        with opener.open(req, timeout=timeout_s) as response:
            status = getattr(response, "status", 200)
            if status is not None and not (200 <= int(status) < 300):
                raise ValueError(f"Unexpected HTTP status {status} from {url!r}")
            raw = response.read(_MAX_CDRAGON_BYTES + 1)
    except (urllib.error.URLError, TimeoutError) as exc:
        raise ValueError(f"Failed to fetch CommunityDragon JSON from {url!r}: {exc}") from exc
    if len(raw) > _MAX_CDRAGON_BYTES:
        raise ValueError(f"CommunityDragon response exceeds {_MAX_CDRAGON_BYTES} byte limit")
    digest = hashlib.sha256(raw).hexdigest()
    if expected_sha256 is not None and digest.casefold() != expected_sha256.casefold():
        raise ValueError(f"CommunityDragon SHA-256 mismatch: expected {expected_sha256}, got {digest}")
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Invalid UTF-8 JSON from {url!r}: {exc}") from exc
    if not isinstance(payload, dict):
        raise ValueError("CommunityDragon JSON root must be an object")
    return payload, digest


def load_champion_traits(catalog_path: str | Path) -> dict[str, list[str]]:
    """Load a champion trait mapping from a catalog or a direct mapping JSON."""
    with Path(catalog_path).open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, Mapping):
        raise ValueError("Champion traits JSON must be an object")
    if data.get("schema") == CATALOG_SCHEMA:
        value = data.get("champion_traits")
    else:
        value = data.get("champion_traits", data)
    if not isinstance(value, Mapping):
        raise ValueError("champion_traits must be an object mapping champion names to trait lists")
    result: dict[str, list[str]] = {}
    for champion, traits in value.items():
        if not isinstance(champion, str) or not champion.strip() or not isinstance(traits, (list, tuple)):
            continue
        result[champion.strip()] = _string_list(traits, sort=True)
    return result


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--input", help="local CDragon JSON input")
    source.add_argument("--fetch", action="store_true", help="fetch CDragon JSON")
    parser.add_argument("--output", required=True, help="catalog JSON output path")
    parser.add_argument("--url", default=DEFAULT_CDRAGON_URL, help="CDragon URL for --fetch")
    parser.add_argument("--set-number", type=int, default=19)
    parser.add_argument("--mutator-prefix", default="TFTSet19")
    args = parser.parse_args(argv)

    if args.fetch:
        payload, raw_sha256 = fetch_cdragon_json(args.url)
    else:
        raw_bytes = Path(args.input).read_bytes()
        raw_sha256 = hashlib.sha256(raw_bytes).hexdigest()
        payload = json.loads(raw_bytes.decode("utf-8"))
        if not isinstance(payload, Mapping):
            raise ValueError("CommunityDragon JSON root must be an object")
    catalog = parse_cdragon_set(
        payload,
        set_number=args.set_number,
        mutator_prefix=args.mutator_prefix,
        source_sha256=raw_sha256,
    )
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(catalog, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
