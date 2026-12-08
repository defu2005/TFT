#!/usr/bin/env python3
"""Plan and launch isolated local gpt-web-gateway instances."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


SCHEMA = "tft.swarm.multi_gateway_pool.v1"
SEALED_RE = re.compile(r"holdout[\W_]*sealed", re.IGNORECASE)


def _integer(value: Any, name: str, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
        raise ValueError(f"{name} must be an integer from {minimum} to {maximum}")
    return value


def _safe_path(value: str | os.PathLike[str], name: str) -> Path:
    raw = os.fspath(value)
    if ".." in Path(raw).parts or SEALED_RE.search(raw):
        raise ValueError(f"{name} contains a forbidden path")
    return Path(raw).expanduser().resolve()


def build_instance_specs(
    gateway_dir: str | os.PathLike[str],
    state_root: str | os.PathLike[str],
    *,
    base_port: int = 3030,
    instances: int = 3,
    concurrency: int = 6,
    api_key: str | None = None,
) -> list[dict[str, Any]]:
    """Build deterministic, secret-free specifications for a gateway pool."""
    gateway = _safe_path(gateway_dir, "gateway-dir")
    root = _safe_path(state_root, "state-root")
    base_port = _integer(base_port, "base_port", 1024, 65535)
    instances = _integer(instances, "instances", 1, 16)
    concurrency = _integer(concurrency, "concurrency", 1, 10)
    if base_port + instances - 1 > 65535:
        raise ValueError("base_port plus instances exceeds 65535")

    del gateway  # Validation only; callers keep the launch directory separately.
    return [
        {
            "slot": f"slot_{i}",
            "port": base_port + i,
            "url": f"http://127.0.0.1:{base_port + i}",
            "auth_dir": str(root / f"slot_{i}" / "auth"),
            "max_concurrent_jobs": concurrency,
            "has_api_key": bool(api_key),
        }
        for i in range(instances)
    ]


def build_launch_env(
    spec: dict[str, Any], *, base_env: dict[str, str] | None = None, api_key: str | None = None
) -> dict[str, str]:
    env = dict(os.environ if base_env is None else base_env)
    auth_dir = str(spec["auth_dir"])
    env.update(
        {
            "PORT": str(spec["port"]),
            "MAX_CONCURRENT_JOBS": str(spec["max_concurrent_jobs"]),
            "AUTH_DIR": auth_dir,
            "SESSION_PATH": str(Path(auth_dir) / "session.json"),
        }
    )
    if api_key is not None:
        env["API_KEY"] = api_key
    return env


def _open_health(opener: Any, request: urllib.request.Request, timeout_s: float) -> tuple[int, str]:
    call = opener or urllib.request.urlopen
    response = call.open(request, timeout=timeout_s) if hasattr(call, "open") else call(request, timeout=timeout_s)
    if isinstance(response, tuple):
        return int(response[0]), str(response[1])
    with response:
        return int(getattr(response, "status", 200)), response.read().decode("utf-8", errors="replace")


def check_pool_health(
    endpoints: list[str] | str, *, timeout_s: float = 2.0, opener: Any = None
) -> dict[str, Any]:
    if isinstance(endpoints, str):
        endpoints = [item.strip() for item in endpoints.split(",") if item.strip()]
    healthy: list[str] = []
    unhealthy: list[str] = []
    statuses: dict[str, str] = {}
    for endpoint in endpoints:
        url = endpoint.rstrip("/") + "/health"
        try:
            status, body = _open_health(opener, urllib.request.Request(url), timeout_s)
            if not 200 <= status < 300:
                raise ValueError(f"http:{status}")
            payload = json.loads(body)
            if not isinstance(payload, dict):
                raise ValueError("invalid-json")
            unknown = payload.get("unknown", 0)
            if isinstance(unknown, bool) or not isinstance(unknown, (int, float)):
                unknown = 1
            if unknown != 0:
                unhealthy.append(endpoint)
                statuses[endpoint] = f"unknown:{unknown}"
            else:
                healthy.append(endpoint)
                statuses[endpoint] = "healthy"
        except (OSError, ValueError, TypeError, urllib.error.URLError, json.JSONDecodeError) as exc:
            unhealthy.append(endpoint)
            detail = str(exc)
            statuses[endpoint] = detail if detail.startswith("http:") else "unreachable"
    return {
        "healthy_endpoints": healthy,
        "unhealthy_endpoints": unhealthy,
        "all_healthy": bool(endpoints) and not unhealthy,
        "endpoints_csv": ",".join(healthy),
        "statuses": statuses,
        "unknown": len(unhealthy),
    }


def format_pool_plan(specs: list[dict[str, Any]]) -> dict[str, Any]:
    safe_slots = [
        {key: value for key, value in spec.items() if key != "api_key" and key != "API_KEY"}
        for spec in specs
    ]
    return {
        "schema": SCHEMA,
        "instances": len(specs),
        "total_capacity": sum(int(spec["max_concurrent_jobs"]) for spec in specs),
        "endpoints_csv": ",".join(spec["url"] for spec in specs),
        "slots": safe_slots,
    }


def _stop_processes(processes: list[subprocess.Popen[Any]]) -> None:
    for process in processes:
        if process.poll() is None:
            process.terminate()
    for process in processes:
        if process.poll() is None:
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gateway-dir")
    parser.add_argument("--state-root")
    parser.add_argument("--base-port", type=int, default=3030)
    parser.add_argument("--instances", type=int, default=3)
    parser.add_argument("--concurrency", type=int, default=6)
    parser.add_argument("--api-key", default=None, help=argparse.SUPPRESS)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--health-only", action="store_true")
    parser.add_argument("--endpoints", default="")
    parser.add_argument("--spawn", action="store_true")
    parser.add_argument("--stop-after-check", action="store_true")
    args = parser.parse_args(argv)
    processes: list[subprocess.Popen[Any]] = []
    try:
        if args.health_only:
            report = check_pool_health(args.endpoints)
            print(json.dumps(report, indent=2))
            return 0 if report["all_healthy"] else 1
        if not args.gateway_dir or not args.state_root:
            parser.error("--gateway-dir and --state-root are required")
        gateway_dir = _safe_path(args.gateway_dir, "gateway-dir")
        specs = build_instance_specs(
            gateway_dir,
            args.state_root,
            base_port=args.base_port,
            instances=args.instances,
            concurrency=args.concurrency,
            api_key=args.api_key or os.environ.get("GPT_WEB_GATEWAY_API_KEY"),
        )
        if args.dry_run:
            print(json.dumps(format_pool_plan(specs), indent=2))
            return 0
        if not args.spawn:
            parser.error("choose --dry-run, --health-only, or --spawn")

        state_root = _safe_path(args.state_root, "state-root")
        for spec in specs:
            slot_root = state_root / spec["slot"]
            auth_dir = Path(spec["auth_dir"])
            logs_dir = slot_root / "logs"
            auth_dir.mkdir(parents=True, exist_ok=True)
            logs_dir.mkdir(parents=True, exist_ok=True)
            env = build_launch_env(spec, api_key=args.api_key or os.environ.get("GPT_WEB_GATEWAY_API_KEY"))
            key = args.api_key or os.environ.get("GPT_WEB_GATEWAY_API_KEY")
            if key is not None:
                env["GPT_WEB_GATEWAY_API_KEY"] = key
            log = (logs_dir / "gateway.log").open("ab")
            try:
                process = subprocess.Popen(
                    ["node", "src/server.js"], cwd=str(gateway_dir), env=env,
                    stdout=log, stderr=subprocess.STDOUT,
                )
            finally:
                log.close()
            processes.append(process)

        deadline = time.monotonic() + 30
        report: dict[str, Any]
        while True:
            report = check_pool_health([spec["url"] for spec in specs])
            if report["all_healthy"] or time.monotonic() >= deadline:
                break
            time.sleep(0.5)
        print(json.dumps(report, indent=2))
        if args.stop_after_check or not report["all_healthy"]:
            _stop_processes(processes)
        elif args.spawn:
            for process in processes:
                process.wait()
        return 0 if report["all_healthy"] else 1
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        _stop_processes(processes)
        return 2
    except KeyboardInterrupt:
        _stop_processes(processes)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
