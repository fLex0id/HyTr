import json
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hytr"))
from passive_health import Window, State, advance, classify
from passive_health_telegram import deliver


class PassiveHealthTest(unittest.TestCase):
    def test_silence_is_not_proof(self):
        self.assertEqual(classify(Window(local="active")), "UNKNOWN")
        self.assertEqual(classify(Window(local="active", attempts=0,
                                         successes=0, failures=0)), "UNKNOWN")

    def test_idle_only_with_positive_control(self):
        self.assertEqual(classify(Window(local="active", attempts=0, successes=0,
                                         failures=0, control_ok=True)), "IDLE")

    def test_control_failure_without_user_demand(self):
        self.assertEqual(classify(Window(local="active", attempts=0, successes=0,
                                         failures=0, control_ok=False)), "DEGRADED")

    def test_filtering_requires_independent_evidence(self):
        args = dict(local="active", attempts=8, successes=1, failures=7)
        self.assertEqual(classify(Window(**args)), "DEGRADED")
        self.assertEqual(classify(Window(**args, external_corroboration=True)),
                         "FILTERING_SUSPECTED")

    def test_partial_and_small_samples(self):
        self.assertEqual(classify(Window(local="active", attempts=2, failures=2)), "UNKNOWN")
        self.assertEqual(classify(Window(local="active", attempts=5, successes=3,
                                         failures=0)), "UNKNOWN")

    def test_invalid_cohort(self):
        with self.assertRaises(ValueError):
            Window(attempts=2, successes=2, failures=1)
        with self.assertRaises(ValueError):
            Window(attempts=-1)

    def test_confirmation_dedup_and_recovery(self):
        bad = Window(local="active", attempts=8, successes=1, failures=7)
        good = Window(local="active", attempts=3, successes=3, failures=0)
        state = State()
        for t in (300, 600):
            result = advance(state, bad, t)
            self.assertIsNone(result.event)
            state = result.state
        result = advance(state, bad, 900)
        self.assertEqual(result.event, "DEGRADED")
        state = result.state
        self.assertIsNone(advance(state, bad, 900).event)
        result = advance(state, bad, 1200)
        self.assertIsNone(result.event)
        state = result.state
        idle = Window(local="active", attempts=0, successes=0, failures=0,
                      control_ok=True)
        for t, w in ((1500, Window(local="active")), (1800, idle),
                     (2100, Window(local="maintenance")), (2400, good)):
            result = advance(state, w, t)
            self.assertIsNone(result.event)
            self.assertEqual(result.state.incident, "DEGRADED")
            state = result.state
        self.assertEqual(advance(state, good, 2700).event, "RECOVERED")

    def test_gap_resets_confirmation(self):
        bad = Window(local="active", control_ok=False)
        state = advance(State(), bad, 300).state
        state = advance(state, bad, 600).state
        self.assertIsNone(advance(state, bad, 1200).event)

    def test_local_failure_and_maintenance(self):
        self.assertEqual(classify(Window(local="failed")), "LOCAL_FAILURE")
        self.assertEqual(classify(Window(local="maintenance", control_ok=False)),
                         "MAINTENANCE")
        state = advance(State(), Window(local="failed"), 300).state
        self.assertEqual(advance(state, Window(local="failed"), 600).event,
                         "LOCAL_FAILURE")

    def test_two_minute_option(self):
        bad = Window(local="active", control_ok=False)
        state = advance(State(), bad, 120, period=120).state
        state = advance(state, bad, 240, period=120).state
        self.assertEqual(advance(state, bad, 360, period=120).event, "DEGRADED")

    def test_period_change_resets_streak(self):
        bad = Window(local="active", control_ok=False)
        state = advance(State(), bad, 120, period=120).state
        state = advance(state, bad, 240, period=120).state
        result = advance(state, bad, 540, period=300)
        self.assertIsNone(result.event)
        self.assertEqual(result.state.streak, 1)
        self.assertEqual(result.state.window_period, 300)

    def test_unsupported_period(self):
        with self.assertRaises(ValueError):
            advance(State(), Window(), 60, period=60)


class TelegramTest(unittest.TestCase):
    token = "123456:" + "A" * 35

    def test_success_and_secret_not_in_argv(self):
        def runner(args, **kw):
            self.assertNotIn(self.token, " ".join(args))
            self.assertIn(self.token, kw["input"])
            self.assertIn("chat_id=%40test_channel", kw["input"])
            self.assertEqual(args[args.index("--noproxy") + 1], "")
            self.assertEqual(args[args.index("--proxy") + 1], "socks5h://127.0.0.1:1080")
            return subprocess.CompletedProcess(args, 0, '{"ok":true}', "")
        self.assertEqual(deliver(self.token, "@test_channel", "report",
                                 role="gateway", runner=runner), (True, None))

    def test_rate_limit(self):
        def runner(args, **kw):
            return subprocess.CompletedProcess(args, 0, json.dumps(
                {"ok": False, "parameters": {"retry_after": 25}}), "")
        self.assertEqual(deliver(self.token, "-10012345", "report", role="gateway", runner=runner),
                         (False, 25))

    def test_failed_delivery(self):
        calls = []
        def runner(args, **kw):
            calls.append(args)
            raise subprocess.TimeoutExpired(args, 15)
        self.assertEqual(deliver(self.token, "-10012345", "report", role="gateway", runner=runner),
                         (False, None))
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][calls[0].index("--proxy") + 1], "socks5h://127.0.0.1:1080")

    def test_terminal_egress_role(self):
        def runner(args, **kw):
            self.assertEqual(args[args.index("--proxy") + 1], "")
            return subprocess.CompletedProcess(args, 0, '{"ok":true}', "")
        self.assertEqual(deliver(self.token, "-10012345", "report", role="server", runner=runner), (True, None))

    def test_unknown_role_rejected(self):
        with self.assertRaises(ValueError):
            deliver(self.token, "-10012345", "report", role="unknown")


if __name__ == "__main__":
    unittest.main()
