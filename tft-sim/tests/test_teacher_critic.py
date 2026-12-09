import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1] / "scripts"))
import teacher_critic as critic


class CriticTests(unittest.TestCase):
    def test_verified_tier_required(self):
        good = dict(ok=True, text='{"action":"roll"}',
                    applied=dict(thinking_mode="extra_high", requested_verified=True, thinking_verified=True))
        with patch.object(critic, "complete", return_value=good) as call:
            self.assertEqual(critic.gateway_query("local","obs")["output"]["action"], "roll")
            self.assertEqual(call.call_args.kwargs["thinking_mode"], "extra_high")
        for update in (dict(thinking_mode="extended"), dict(requested_verified=False),
                       dict(thinking_fallback="high"), dict(thinking_verified=False)):
            with patch.object(critic, "complete", return_value=dict(good, applied={**good["applied"], **update})):
                with self.assertRaises(ValueError):
                    critic.gateway_query("local","obs")
