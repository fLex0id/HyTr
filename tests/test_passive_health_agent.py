import sys
import unittest
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hytr"))
import passive_health_agent as agent
from passive_health import State, Window, classify


class RuntimeTest(unittest.TestCase):
    def test_control_is_not_user_activity(self):
        self.assertEqual(classify(Window(local="active", control_ok=True)), "REACHABLE")

    def test_russian_status_and_stale_observation(self):
        state = State(status="HEALTHY", last_window=300, window_period=300)
        data = {"states": {"Клиентский вход": asdict(state)},
                "local": {"Клиентский вход": "active"}, "last_delivery": "PENDING"}
        text = agent.report("gateway", data, 300)
        self.assertIn("Работает штатно", text)
        self.assertIn("ожидает доставки", text)
        self.assertNotIn("HEALTHY", text)
        self.assertNotIn("PENDING", text)
        stale = agent.report("gateway", data, 901)
        self.assertIn("Недостаточно данных", stale)
        self.assertNotIn("Работает штатно", stale)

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
            agent.flush("gateway", data, 1000)
            agent.flush("gateway", data, 1100)
        self.assertEqual(send.call_count, 1)
        self.assertEqual(data["queue"], ["report"])
        self.assertEqual(data["retry_at"], 2800)

    def test_outbox_success_removes_one(self):
        data = {"queue": ["first", "second"], "retry_at": 0}
        with patch.object(agent, "credentials", return_value=("token", "chat")), \
             patch.object(agent, "deliver", return_value=(True, None)), \
             patch.object(agent, "save_state"):
            agent.flush("gateway", data, 1000)
        self.assertEqual(data["queue"], ["second"])


if __name__ == "__main__":
    unittest.main()
