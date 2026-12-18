import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hytr"))
from passive_health_reference import Observation, correlate


def obs(origin, outcome, at=100, method="getMe"):
    return Observation(at, outcome, origin, method)


class ReferenceTest(unittest.TestCase):
    def test_gateway_success_and_api_rejection_prove_response(self):
        for outcome in ("ok", "api_error"):
            self.assertEqual(correlate(obs("gateway", outcome), None, 100),
                             "CASCADE_API_REACHABLE")

    def test_missing_gateway_not_a_failure(self):
        self.assertEqual(correlate(None, obs("server", "ok"), 100),
                         "SERVER_API_REACHABLE")
        self.assertEqual(correlate(None, None, 100), "UNKNOWN")

    def test_comparison_requires_matching_egress(self):
        g, s = obs("gateway", "no_response"), obs("server", "ok")
        self.assertEqual(correlate(g, s, 100), "CASCADE_API_NO_RESPONSE")
        self.assertEqual(correlate(g, s, 100, comparable_egress=True),
                         "CASCADE_PATH_SUSPECTED")

    def test_joint_failure_not_proof_of_filtering(self):
        self.assertEqual(correlate(obs("gateway", "no_response"),
                                   obs("server", "no_response"), 100,
                                   comparable_egress=True),
                         "SHARED_API_OR_NETWORK_FAILURE_POSSIBLE")

    def test_stale_future_or_noncontemporaneous(self):
        self.assertEqual(correlate(obs("gateway", "ok", 1), None, 200),
                         "UNKNOWN")
        self.assertEqual(correlate(obs("gateway", "ok", 201), None, 200),
                         "UNKNOWN")
        self.assertEqual(correlate(obs("gateway", "no_response", 200),
                                   obs("server", "ok", 100), 200,
                                   comparable_egress=True),
                         "CASCADE_API_NO_RESPONSE")

    def test_invalid_origin(self):
        with self.assertRaises(ValueError):
            correlate(obs("server", "ok"), None, 100)


if __name__ == "__main__":
    unittest.main()
