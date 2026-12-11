from __future__ import annotations

import unittest

from app.session_history import SessionHistory, ToolInteraction


class SessionHistoryTests(unittest.TestCase):
    def test_iterations_preserve_order_and_tool_results_as_part_of_the_turn(self) -> None:
        history = SessionHistory()
        tool_interaction = ToolInteraction(
            call_id="call-1",
            name="run_shell",
            arguments={"command": "pwd"},
            result="/workspace",
        )

        history.add_iteration(
            "first request",
            "first answer",
            (tool_interaction,),
        )
        history.add_iteration("second request", "second answer")

        self.assertEqual(len(history.iterations), 2)
        self.assertEqual(history.iterations[0].user_message, "first request")
        self.assertEqual(history.iterations[0].assistant_response, "first answer")
        self.assertEqual(
            history.iterations[0].tool_interactions,
            (tool_interaction,),
        )
        self.assertEqual(history.iterations[1].user_message, "second request")

    def test_histories_are_independent_and_clear_removes_only_its_iterations(self) -> None:
        first_session = SessionHistory()
        second_session = SessionHistory()
        first_session.add_iteration("request", "answer")
        second_session.add_iteration("other request", "other answer")

        first_session.clear()

        self.assertEqual(first_session.iterations, ())
        self.assertEqual(
            second_session.iterations[0].user_message,
            "other request",
        )


if __name__ == "__main__":
    unittest.main()
