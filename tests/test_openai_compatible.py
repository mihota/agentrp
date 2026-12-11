from __future__ import annotations

import json
import unittest
from unittest.mock import MagicMock, patch

from app.model_provider import ModelParameters, ModelProviderConfig
from app.openai_compatible import (
    ModelRequestError,
    OpenAICompatibleClient,
)
from app.tool_calling import TextResponse, run_shell_tool_definition


def provider_config() -> ModelProviderConfig:
    return ModelProviderConfig(
        provider="openai-compatible",
        model="test-model",
        active=True,
        api_key_env=None,
        endpoint="https://example.test/v1/",
        parameters=ModelParameters(
            temperature=0.2,
            top_p=0.9,
            max_tokens=128,
        ),
    )


class OpenAICompatibleClientTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = OpenAICompatibleClient(
            provider_config(),
            api_key="test-key",
        )

    def mock_api_response(self, body: object) -> MagicMock:
        response = MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = json.dumps(body).encode("utf-8")
        return response

    def test_text_response_and_request_payload_are_normalized(self) -> None:
        response_body = {
            "choices": [{"message": {"content": "Hello", "role": "assistant"}}]
        }
        with patch(
            "app.openai_compatible.urlopen",
            return_value=self.mock_api_response(response_body),
        ) as urlopen_mock:
            result = self.client.complete(
                [{"role": "user", "content": "Hi"}],
                tools=[run_shell_tool_definition()],
            )

        self.assertEqual(result, TextResponse("Hello"))
        request_call = urlopen_mock.call_args_list[0]
        request = request_call[0][0]
        self.assertEqual(request.full_url, "https://example.test/v1/chat/completions")
        self.assertEqual(request.get_header("Authorization"), "Bearer test-key")
        self.assertEqual(request_call[1]["timeout"], 60.0)
        payload = json.loads(request.data)
        self.assertEqual(payload["model"], "test-model")
        self.assertEqual(payload["temperature"], 0.2)
        self.assertEqual(payload["top_p"], 0.9)
        self.assertEqual(payload["max_tokens"], 128)
        self.assertEqual(payload["tools"][0]["type"], "function")
        self.assertEqual(payload["tools"][0]["function"]["name"], "run_shell")

    def test_tool_call_response_is_normalized_to_internal_contract(self) -> None:
        response_body = {
            "choices": [
                {
                    "message": {
                        "content": None,
                        "tool_calls": [
                            {
                                "id": "call_1",
                                "type": "function",
                                "function": {
                                    "name": "run_shell",
                                    "arguments": '{"command":"pwd"}',
                                },
                            }
                        ],
                    }
                }
            ]
        }
        with patch(
            "app.openai_compatible.urlopen",
            return_value=self.mock_api_response(response_body),
        ):
            result = self.client.complete([{"role": "user", "content": "Show cwd"}])

        self.assertEqual(
            result,
            {
                "type": "tool_call",
                "id": "call_1",
                "name": "run_shell",
                "arguments": {"command": "pwd"},
            },
        )

    def test_multiple_or_malformed_tool_calls_are_rejected(self) -> None:
        malformed_responses = (
            {
                "choices": [
                    {
                        "message": {
                            "tool_calls": [
                                {"id": "one", "function": {"name": "run_shell", "arguments": "{}"}},
                                {"id": "two", "function": {"name": "run_shell", "arguments": "{}"}},
                            ]
                        }
                    }
                ]
            },
            {
                "choices": [
                    {
                        "message": {
                            "tool_calls": [
                                {
                                    "id": "bad",
                                    "function": {
                                        "name": "run_shell",
                                        "arguments": "[]",
                                    },
                                }
                            ]
                        }
                    }
                ]
            },
            {"choices": []},
        )
        for response_body in malformed_responses:
            with self.subTest(response=response_body), patch(
                "app.openai_compatible.urlopen",
                return_value=self.mock_api_response(response_body),
            ), self.assertRaises(ModelRequestError):
                self.client.complete([{"role": "user", "content": "test"}])

    def test_invalid_json_response_and_transport_errors_are_explicit(self) -> None:
        response = MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = b"not-json"
        with patch("app.openai_compatible.urlopen", return_value=response):
            with self.assertRaisesRegex(ModelRequestError, "invalid JSON"):
                self.client.complete([])

        with patch(
            "app.openai_compatible.urlopen",
            side_effect=TimeoutError("timeout"),
        ):
            with self.assertRaisesRegex(ModelRequestError, "Could not connect"):
                self.client.complete([])

    def test_unset_optional_parameters_are_not_sent(self) -> None:
        self.client = OpenAICompatibleClient(
            ModelProviderConfig(
                provider="openai-compatible",
                model="test-model",
                active=True,
                api_key_env=None,
                endpoint=None,
                parameters=ModelParameters(),
            ),
        )
        response_body = {
            "choices": [{"message": {"content": "ok", "role": "assistant"}}]
        }
        with patch(
            "app.openai_compatible.urlopen",
            return_value=self.mock_api_response(response_body),
        ) as urlopen_mock:
            self.client.complete([])
        request = urlopen_mock.call_args_list[0][0][0]
        payload = json.loads(request.data)
        self.assertNotIn("temperature", payload)
        self.assertNotIn("top_p", payload)
        self.assertNotIn("max_tokens", payload)
        self.assertNotIn("Authorization", request.headers)


if __name__ == "__main__":
    unittest.main()
