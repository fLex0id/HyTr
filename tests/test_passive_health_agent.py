import sys
import unittest
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hytr"))
import passive_health_agent as agent
from passive_health import State, Window, classify, advance


class RuntimeTest(unittest.TestCase):
    def test_control_is_not_user_activity(self):
        self.assertEqual(classify(Window(local="active", control_ok=True)), "REACHABLE")

    def test_russian_status_and_stale_observation(self):
        name = "Клиентский вход (служба)"
        state = State(status="LOCAL_OK", candidate="LOCAL_OK", last_window=300, window_period=300)
        data = {"states": {name: asdict(state), "DNS напрямую": asdict(State())},
                "local": {name: "active"}, "last_tick": 300, "queue": ["test"]}
        text = agent.report("gateway", data, 300)
        self.assertIn("🟢 Hysteria2 (sing-box): работает", text)
        self.assertIn("Ожидает отправки: 1", text)
        self.assertNotIn("DNS", text)
        self.assertNotIn("LOCAL_OK", text)
        self.assertNotIn("Недостаточно данных", text)
        stale = agent.report("gateway", data, 901)
        self.assertIn("Нет свежих данных", stale)
        self.assertNotIn("Hysteria2", stale)

    def test_local_recovery_not_path_health(self):
        failed = Window(local="failed", local_only=True)
        active = Window(local="active", local_only=True)
        state = advance(State(), failed, 300).state
        state = advance(state, failed, 600).state
        self.assertEqual(state.incident, "LOCAL_FAILURE")
        state = advance(state, active, 900).state
        recovered = advance(state, active, 1200)
        self.assertEqual(recovered.event, "RECOVERED")
        self.assertEqual(recovered.state.status, "LOCAL_OK")
        self.assertEqual(classify(Window(local="active")), "UNKNOWN")

    def test_external_reference_opt_in_interval_and_rate_limit(self):
        data = {"queue": [], "reference_period": 0}
        with patch.object(agent, "credentials", return_value=("token", "chat")), \
             patch.object(agent, "probe", return_value=("api_error", 1800)) as call:
            agent.reference_tick("server", data, 1000)
            call.assert_not_called()
            data["reference_period"] = 900
            agent.reference_tick("server", data, 1000)
            self.assertEqual(data["reference"]["outcome"], "api_error")
            self.assertEqual(data["retry_at"], 2800)
            agent.reference_tick("server", data, 2000)
            call.assert_called_once_with("token", role="server")
            self.assertIn("API отвечает", agent.reference_ru(data, 1001))
            self.assertIn("нет свежих данных", agent.reference_ru(data, 2901))

    def test_no_extra_probe_with_queued_report(self):
        data = {"queue": ["report"], "reference_period": 900}
        with patch.object(agent, "probe") as call:
            agent.reference_tick("server", data, 1000)
            call.assert_not_called()

    def test_observations_do_not_claim_network_health_from_service(self):
        with patch.object(agent, "unit", return_value="active"), \
             patch.object(agent, "watchdog_control", return_value=(True, 123)):
            result, stamp = agent.observations("gateway", True, 1000, 0, 300)
        self.assertEqual(stamp, 123)
        self.assertNotIn("Клиентский путь IPv4/IPv6", result)
        self.assertEqual(classify(result["Клиентский вход (служба)"]), "LOCAL_OK")
        self.assertNotIn("Межсерверный путь", result)
        self.assertEqual(classify(result["Исходящий путь через каскад"]), "REACHABLE")

    def test_queue_bounded(self):
        data = {"queue": [], "dropped": 0}
        for i in range(agent.MAX_QUEUE + 1):
            agent.enqueue(data, str(i))
        self.assertEqual(len(data["queue"]), agent.MAX_QUEUE)
        self.assertEqual(data["dropped"], 1)
        self.assertEqual(data["queue"][0], "1")

    def test_outbox_retry_does_not_discard(self):
        data = {"queue": ["report"], "retry_at": 0}
        with patch.object(agent, "credentials", return_value=("token", "chat")), \
             patch.object(agent, "deliver", return_value=(False, 1800)) as send, \
             patch.object(agent, "save_state"):
            agent.flush("server", data, 1000)
            agent.flush("server", data, 1100)
        self.assertEqual(send.call_count, 1)
        self.assertEqual(data["queue"], ["report"])
        self.assertEqual(data["retry_at"], 2800)

    def test_outbox_success_removes_one(self):
        data = {"queue": ["first", "second"], "retry_at": 0}
        with patch.object(agent, "credentials", return_value=("token", "chat")), \
             patch.object(agent, "deliver", return_value=(True, None)), \
             patch.object(agent, "save_state"):
            agent.flush("server", data, 1000)
        self.assertEqual(data["queue"], ["second"])


if __name__ == "__main__":
    unittest.main()
