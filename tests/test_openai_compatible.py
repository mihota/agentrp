from __future__ import annotations

import json
import unittest
from unittest.mock import MagicMock, patch

from app.model_provider import (
    ModelConfigurationError,
    ModelParameters,
    ModelProviderConfig,
)
from app.model_client import (
    DEFAULT_OLLAMA_ENDPOINT,
    ModelRequestError,
    ModelProviderClient,
    create_model_client,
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
        self.client = ModelProviderClient(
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
            "app.model_client.urlopen",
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
            "app.model_client.urlopen",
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
                "app.model_client.urlopen",
                return_value=self.mock_api_response(response_body),
            ), self.assertRaises(ModelRequestError):
                self.client.complete([{"role": "user", "content": "test"}])

    def test_invalid_json_response_and_transport_errors_are_explicit(self) -> None:
        response = MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = b"not-json"
        with patch("app.model_client.urlopen", return_value=response):
            with self.assertRaisesRegex(ModelRequestError, "invalid JSON"):
                self.client.complete([])

        with patch(
            "app.model_client.urlopen",
            side_effect=TimeoutError("timeout"),
        ):
            with self.assertRaisesRegex(ModelRequestError, "Could not connect"):
                self.client.complete([])

    def test_unset_optional_parameters_are_not_sent(self) -> None:
        self.client = ModelProviderClient(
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
            "app.model_client.urlopen",
            return_value=self.mock_api_response(response_body),
        ) as urlopen_mock:
            self.client.complete([])
        request = urlopen_mock.call_args_list[0][0][0]
        payload = json.loads(request.data)
        self.assertNotIn("temperature", payload)
        self.assertNotIn("top_p", payload)
        self.assertNotIn("max_tokens", payload)
        self.assertNotIn("Authorization", request.headers)

    def test_ollama_request_uses_provider_specific_parameter_format(self) -> None:
        config = ModelProviderConfig(
            provider="ollama",
            model="test-model",
            active=True,
            api_key_env=None,
            endpoint=None,
            parameters=ModelParameters(
                temperature=0.2,
                top_p=0.9,
                max_tokens=128,
                stream=False,
                think=True,
            ),
        )
        client = create_model_client(config, environ={})
        response_body = {"message": {"content": "Hello"}}
        with patch(
            "app.model_client.urlopen",
            return_value=self.mock_api_response(response_body),
        ) as urlopen_mock:
            result = client.complete(
                [{"role": "user", "content": "Hi"}],
                tools=[run_shell_tool_definition()],
            )

        request = urlopen_mock.call_args.args[0]
        self.assertEqual(
            request.full_url,
            f"{DEFAULT_OLLAMA_ENDPOINT}/api/chat",
        )
        payload = json.loads(request.data)
        self.assertEqual(payload["stream"], False)
        self.assertEqual(payload["think"], True)
        self.assertNotIn("stream", payload["options"])
        self.assertNotIn("think", payload["options"])
        self.assertEqual(
            payload["options"],
            {"temperature": 0.2, "top_p": 0.9, "num_predict": 128},
        )
        self.assertEqual(payload["tools"][0]["function"]["name"], "run_shell")
        self.assertEqual(result, TextResponse("Hello"))

    def test_ollama_streamed_response_is_combined(self) -> None:
        config = ModelProviderConfig(
            provider="ollama",
            model="test-model",
            active=True,
            api_key_env=None,
            endpoint=None,
            parameters=ModelParameters(stream=True),
        )
        client = create_model_client(config, environ={})
        body = (
            '{"message":{"content":"Hel"},"done":false}\n'
            '{"message":{"content":"lo"},"done":true}\n'
        ).encode()
        response = MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = body
        with patch("app.model_client.urlopen", return_value=response):
            result = client.complete([])

        self.assertEqual(result, TextResponse("Hello"))

    def test_ollama_tool_call_response_is_normalized(self) -> None:
        config = ModelProviderConfig(
            provider="ollama",
            model="test-model",
            active=True,
            api_key_env=None,
            endpoint=None,
            parameters=ModelParameters(stream=False),
        )
        client = create_model_client(config, environ={})
        response_body = {
            "message": {
                "content": "",
                "tool_calls": [
                    {
                        "function": {
                            "name": "run_shell",
                            "arguments": {"command": "pwd"},
                        }
                    }
                ],
            }
        }
        with patch(
            "app.model_client.urlopen",
            return_value=self.mock_api_response(response_body),
        ):
            result = client.complete(
                [{"role": "user", "content": "Show cwd"}],
                tools=[run_shell_tool_definition()],
            )

        self.assertEqual(result["type"], "tool_call")
        self.assertEqual(result["name"], "run_shell")
        self.assertEqual(result["arguments"], {"command": "pwd"})

    def test_ollama_tool_history_is_formatted_for_native_api(self) -> None:
        config = ModelProviderConfig(
            provider="ollama",
            model="test-model",
            active=True,
            api_key_env=None,
            endpoint=None,
            parameters=ModelParameters(stream=False),
        )
        client = create_model_client(config, environ={})
        response_body = {"message": {"content": "done"}}
        with patch(
            "app.model_client.urlopen",
            return_value=self.mock_api_response(response_body),
        ) as urlopen_mock:
            client.complete(
                [
                    {
                        "role": "assistant",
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
                    },
                    {
                        "role": "tool",
                        "tool_call_id": "call_1",
                        "content": "result",
                    },
                ]
            )

        payload = json.loads(urlopen_mock.call_args.args[0].data)
        self.assertEqual(
            payload["messages"],
            [
                {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "function": {
                                "name": "run_shell",
                                "arguments": {"command": "pwd"},
                            }
                        }
                    ],
                },
                {"role": "tool", "content": "result"},
            ],
        )

    def test_think_is_rejected_for_openai_compatible_provider(self) -> None:
        config = ModelProviderConfig(
            provider="openai-compatible",
            model="test-model",
            active=True,
            api_key_env=None,
            endpoint=None,
            parameters=ModelParameters(think=True),
        )
        client = create_model_client(config, environ={})

        with self.assertRaisesRegex(ModelConfigurationError, "think"):
            client.complete([{"role": "user", "content": "Hi"}])


if __name__ == "__main__":
    unittest.main()
