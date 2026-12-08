import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path

import multi_gateway_pool as pool


class MultiGatewayPoolTests(unittest.TestCase):
    def test_specs_are_deterministic_and_redact_secrets(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            specs = pool.build_instance_specs(
                root / "gateway", root / "state", instances=3, concurrency=4,
                api_key="never-print-this",
            )
            self.assertEqual([s["slot"] for s in specs], ["slot_0", "slot_1", "slot_2"])
            self.assertEqual([s["port"] for s in specs], [3030, 3031, 3032])
            self.assertEqual(specs[1]["auth_dir"], str(root / "state" / "slot_1" / "auth"))
            self.assertTrue(all(s["has_api_key"] for s in specs))
            plan = pool.format_pool_plan(specs)
            self.assertEqual(plan["total_capacity"], 12)
            self.assertEqual(plan["endpoints_csv"], "http://127.0.0.1:3030,http://127.0.0.1:3031,http://127.0.0.1:3032")
            self.assertNotIn("never-print-this", json.dumps(plan))
            self.assertNotIn('"api_key"', json.dumps(specs))

    def test_validation_rejects_invalid_bounds_and_paths(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for kwargs in ({"instances": 0}, {"concurrency": 99}, {"instances": True}):
                with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                    pool.build_instance_specs(root / "gateway", root / "state", **kwargs)
            for bad in (root / ".." / "outside", root / "holdout-sealed"):
                with self.subTest(path=bad), self.assertRaises(ValueError):
                    pool.build_instance_specs(bad, root / "state")
            with self.assertRaises(ValueError):
                pool.build_instance_specs(root / "gateway", root / "foo_holdout_sealed")

    def test_launch_env_sets_slot_settings_without_mutating_base_env(self):
        base = {"KEEP": "yes", "API_KEY": "old"}
        spec = {"port": 3034, "max_concurrent_jobs": 7, "auth_dir": "C:/state/slot_4/auth"}
        env = pool.build_launch_env(spec, base_env=base, api_key="runtime-secret")
        self.assertEqual(env["PORT"], "3034")
        self.assertEqual(env["MAX_CONCURRENT_JOBS"], "7")
        self.assertEqual(env["AUTH_DIR"], "C:/state/slot_4/auth")
        self.assertEqual(env["SESSION_PATH"], os.path.normpath("C:/state/slot_4/auth/session.json"))
        self.assertEqual(env["API_KEY"], "runtime-secret")
        self.assertEqual(base["API_KEY"], "old")

    def test_health_reports_mixed_results_accurately(self):
        responses = [(200, '{"status":"ok","unknown":0}'), (200, '{"status":"ok","unknown":1}'), OSError("offline")]

        class Opener:
            def open(self, request, timeout):
                result = responses.pop(0)
                if isinstance(result, Exception):
                    raise result
                return result

        endpoints = ["http://127.0.0.1:3030", "http://127.0.0.1:3031", "http://127.0.0.1:3032"]
        report = pool.check_pool_health(endpoints, opener=Opener())
        self.assertEqual(report["healthy_endpoints"], [endpoints[0]])
        self.assertEqual(report["unhealthy_endpoints"], endpoints[1:])
        self.assertFalse(report["all_healthy"])
        self.assertEqual(report["endpoints_csv"], endpoints[0])
        self.assertEqual(report["unknown"], 2)
        self.assertEqual(report["statuses"][endpoints[1]], "unknown:1")
        self.assertEqual(report["statuses"][endpoints[2]], "unreachable")

    def test_dry_run_prints_valid_plan_json(self):
        with tempfile.TemporaryDirectory() as temp:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = pool.main(["--gateway-dir", str(Path(temp) / "gateway"), "--state-root", str(Path(temp) / "state"), "--dry-run"])
            self.assertEqual(code, 0)
            plan = json.loads(out.getvalue())
            self.assertEqual(plan["schema"], "tft.swarm.multi_gateway_pool.v1")
            self.assertEqual(plan["instances"], 3)

    def test_callable_opener_receives_timeout_keyword_like_urlopen(self):
        seen = {}

        def fake_urlopen(request, data=None, timeout=None):
            seen["data"] = data
            seen["timeout"] = timeout
            return (200, '{"status": "ok"}')

        report = pool.check_pool_health("http://127.0.0.1:3030", timeout_s=3.5, opener=fake_urlopen)
        self.assertIsNone(seen["data"])
        self.assertEqual(seen["timeout"], 3.5)
        self.assertTrue(report["all_healthy"])
        self.assertEqual(report["statuses"]["http://127.0.0.1:3030"], "healthy")


if __name__ == "__main__":
    unittest.main()
