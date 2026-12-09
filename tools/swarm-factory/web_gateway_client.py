#!/usr/bin/env python3
"""Standard-library client for the local gpt-web-gateway server."""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable

DEFAULT_BASE_URL = "http://127.0.0.1:3030"
ENV_API_KEY = "GPT_WEB_GATEWAY_API_KEY"
SEALED_RE = re.compile(r"holdout[\W_]*sealed|sealed[\W_]*holdout", re.I)


def reject_sealed(value: Any, label: str = "input") -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            reject_sealed(key, label)
            reject_sealed(item, label)
    elif isinstance(value, (list, tuple)):
        for item in value:
            reject_sealed(item, label)
    elif value is not None and SEALED_RE.search(str(value)):
        raise ValueError(f"{label} contains forbidden holdout-sealed reference")


def resolve_api_key(api_key: str | None = None) -> str:
    key = api_key if api_key is not None else os.environ.get(ENV_API_KEY, "")
    key = key.strip()
    if not key:
        raise ValueError(f"missing gateway API key (set {ENV_API_KEY} or pass --api-key)")
    return key


def _default_opener(req: urllib.request.Request, timeout_s: float) -> tuple[int, str]:
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        return int(resp.status), resp.read().decode("utf-8", errors="replace")


def _validate_base_url_transport(url: str, has_auth: bool) -> None:
    parsed = urllib.parse.urlparse(url)
    scheme = (parsed.scheme or "").lower()
    host = (parsed.hostname or "").lower()
    if scheme == "https":
        return
    if scheme != "http":
        raise ValueError(f"unsupported gateway URL scheme: {scheme!r}")
    if has_auth and host not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError(f"refusing cleartext HTTP with credentials for non-loopback host {host!r}; use https://")


def _request_json(
    url: str,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    api_key: str | None = None,
    timeout_s: float = 30.0,
    opener: Callable[[urllib.request.Request, float], Any] | None = None,
) -> dict[str, Any]:
    _validate_base_url_transport(url, api_key is not None)
    headers: dict[str, str] = {}
    if api_key is not None:
        headers["Authorization"] = f"Bearer {api_key}"
    data: bytes | None = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    call = opener or _default_opener
    try:
        res = call(req, timeout_s)
        if isinstance(res, tuple):
            status, body = int(res[0]), str(res[1])
        else:
            status = int(getattr(res, "status", 200))
            raw = res.read()
            body = raw.decode("utf-8", errors="replace") if isinstance(raw, (bytes, bytearray)) else str(raw)
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code} from {url}: {err_body[:400]}") from exc
    if status >= 400:
        raise RuntimeError(f"HTTP {status} from {url}: {body[:400]}")
    parsed = json.loads(body)
    if not isinstance(parsed, dict):
        raise ValueError("gateway response must be a JSON object")
    return parsed


def health_check(
    base_url: str = DEFAULT_BASE_URL,
    api_key: str | None = None,
    timeout_s: float = 10.0,
    opener: Callable[[urllib.request.Request, float], Any] | None = None,
) -> dict[str, Any]:
    base = base_url.rstrip("/")
    health = _request_json(f"{base}/health", method="GET", api_key=None, timeout_s=timeout_s, opener=opener)
    live = _request_json(f"{base}/health/live", method="GET", api_key=api_key, timeout_s=timeout_s, opener=opener)
    return {"health": health, "live": live}


def list_tools(
    base_url: str = DEFAULT_BASE_URL,
    api_key: str | None = None,
    search: str | None = None,
    timeout_s: float = 45.0,
    opener: Callable[[urllib.request.Request, float], Any] | None = None,
) -> dict[str, Any]:
    key = resolve_api_key(api_key)
    base = base_url.rstrip("/")
    query = f"?search={urllib.parse.quote(search)}" if search else ""
    return _request_json(f"{base}/v1/tools{query}", method="GET", api_key=key, timeout_s=timeout_s, opener=opener)


def complete(
    prompt: str,
    base_url: str = DEFAULT_BASE_URL,
    api_key: str | None = None,
    thinking_mode: str = "extra_high",
    tools: list[str] | None = None,
    conversation_id: str | None = None,
    timeout_s: float = 150.0,
    opener: Callable[[urllib.request.Request, float], Any] | None = None,
) -> dict[str, Any]:
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("prompt must be a non-empty string")
    reject_sealed(prompt, "prompt")
    if tools is not None:
        reject_sealed(tools, "tools")
    if conversation_id is not None:
        reject_sealed(conversation_id, "conversation_id")
    if isinstance(timeout_s, bool) or timeout_s <= 0 or timeout_s > 300:
        raise ValueError("timeout_s must be in (0, 300]")
    key = resolve_api_key(api_key)

    payload: dict[str, Any] = {
        "messages": [{"role": "user", "content": prompt}],
        "thinking_mode": "extra_high" if thinking_mode == "xhigh" else thinking_mode,
    }
    if tools is None:
        tools = ["github", "google_drive"]
    if tools:
        payload["tools"] = [str(t).strip() for t in tools if str(t).strip()]
    if conversation_id:
        payload["conversation_id"] = conversation_id

    data = _request_json(
        f"{base_url.rstrip('/')}/v1/chat/completions",
        method="POST",
        payload=payload,
        api_key=key,
        timeout_s=timeout_s,
        opener=opener,
    )
    choices = data.get("choices") or []
    text = ""
    if choices and isinstance(choices[0], dict):
        text = str((choices[0].get("message") or {}).get("content") or "")
    conv_id = data.get("conversation_id")
    applied = data.get("applied") if isinstance(data.get("applied"), dict) else {}
    tools_applied = applied.get("tools") if isinstance(applied.get("tools"), dict) else None
    thinking_ok = bool(applied.get("thinking_verified", False))
    tools_ok = True if not payload.get("tools") else bool(tools_applied and tools_applied.get("verified") is True)
    return {
        "ok": bool(data.get("ok", True)),
        "text": text,
        "conversation_id": conv_id,
        "url": f"https://chatgpt.com/c/{conv_id}" if conv_id else None,
        "applied": applied,
        "requested": data.get("requested"),
        "verified": thinking_ok and tools_ok,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default=os.environ.get("GPT_WEB_GATEWAY_URL", DEFAULT_BASE_URL))
    parser.add_argument("--api-key")
    parser.add_argument("--health", action="store_true")
    parser.add_argument("--tools", action="store_true")
    parser.add_argument("--search")
    parser.add_argument("--prompt")
    parser.add_argument("--prompt-file", type=Path)
    parser.add_argument("--thinking-mode", default="extra_high")
    parser.add_argument("--with-tools", default="")
    parser.add_argument("--conversation-id")
    parser.add_argument("--timeout-s", type=float, default=150.0)
    args = parser.parse_args(argv)
    try:
        if args.health:
            print(json.dumps(health_check(args.base_url, args.api_key), indent=2))
            return 0
        if args.tools:
            print(json.dumps(list_tools(args.base_url, args.api_key, search=args.search), indent=2))
            return 0
        prompt_text = args.prompt
        if args.prompt_file is not None:
            reject_sealed(str(args.prompt_file), "prompt file path")
            prompt_text = args.prompt_file.read_text(encoding="utf-8")
        if not prompt_text:
            raise ValueError("provide --health, --tools, or --prompt/--prompt-file")
        tools_list = [t.strip() for t in args.with_tools.split(",") if t.strip()]
        res = complete(
            prompt_text,
            base_url=args.base_url,
            api_key=args.api_key,
            thinking_mode=args.thinking_mode,
            tools=tools_list or None,
            conversation_id=args.conversation_id,
            timeout_s=args.timeout_s,
        )
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0
    except (ValueError, RuntimeError, OSError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
