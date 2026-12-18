from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from app.model_provider import (
    ModelConfigurationError,
    ModelParameters,
    ModelProviderConfig,
)
from app.model_client import (
    DEFAULT_OLLAMA_ENDPOINT,
    ModelRequestError,
    ModelRequestTimeout,
    ModelConfigurationError,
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

    def test_configured_runtime_timeout_is_used_for_request(self) -> None:
        config = ModelProviderConfig(
            provider="openai-compatible",
            model="test-model",
            active=True,
            api_key_env=None,
            endpoint=None,
            parameters=ModelParameters(),
            model_timeout_seconds=12.5,
        )
        client = create_model_client(config, environ={})
        response_body = {
            "choices": [{"message": {"content": "ok", "role": "assistant"}}]
        }
        with patch(
            "app.model_client.urlopen",
            return_value=self.mock_api_response(response_body),
        ) as urlopen_mock:
            client.complete([])

        self.assertEqual(urlopen_mock.call_args.kwargs["timeout"], 12.5)

    def test_debug_logging_redacts_secrets_and_excludes_request_content(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            log_path = Path(directory) / "logs" / "debug.jsonl"
            config = ModelProviderConfig(
                provider="openai-compatible",
                model="test-model",
                active=True,
                api_key_env=None,
                endpoint=None,
                parameters=ModelParameters(),
                debug_logging=True,
                debug_log_file=str(log_path),
            )
            client = ModelProviderClient(config, api_key="client-key-secret")
            response_body = {
                "choices": [
                    {
                        "message": {
                            "content": (
                                "answer Bearer bearer-secret token: response-secret "
                                "access_token=oauth-secret api_key=key-secret-xyz "
                                "sk-1234567890"
                            ),
                            "role": "assistant",
                        }
                    }
                ]
            }
            with patch(
                "app.model_client.urlopen",
                return_value=self.mock_api_response(response_body),
            ):
                client.complete(
                    [{"role": "user", "content": "prompt-secret"}],
                    tools=[
                        {
                            "name": "run_shell",
                            "description": "command-secret",
                            "parameters": {"type": "object"},
                        }
                    ],
                )

            log_contents = log_path.read_text(encoding="utf-8")
            event = json.loads(log_contents)
            self.assertEqual(event["provider"], "openai-compatible")
            self.assertEqual(event["model"], "test-model")
            self.assertEqual(event["stage"], "model_request")
            self.assertEqual(event["response_type"], "text")
            self.assertIn("Bearer [REDACTED]", event["excerpt"])
            self.assertIn("token: [REDACTED]", event["excerpt"])
            self.assertIn("access_token=[REDACTED]", event["excerpt"])
            for secret in (
                "bearer-secret",
                "response-secret",
                "oauth-secret",
                "key-secret-xyz",
                "1234567890",
                "prompt-secret",
                "command-secret",
                "client-key-secret",
            ):
                self.assertNotIn(secret, log_contents)

    def test_debug_log_rotates_and_limits_response_excerpt(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            log_path = Path(directory) / "debug.jsonl"
            config = ModelProviderConfig(
                provider="openai-compatible",
                model="test-model",
                active=True,
                api_key_env=None,
                endpoint=None,
                parameters=ModelParameters(),
                debug_logging=True,
                debug_log_file=str(log_path),
                debug_log_max_bytes=1200,
                debug_log_backup_count=2,
            )
            client = ModelProviderClient(config)
            response_body = {
                "choices": [{"message": {"content": "x" * 600, "role": "assistant"}}]
            }
            with patch(
                "app.model_client.urlopen",
                return_value=self.mock_api_response(response_body),
            ):
                client.complete([])
                client.complete([])

            self.assertTrue(Path(f"{log_path}.1").exists())
            current_event = json.loads(log_path.read_text(encoding="utf-8"))
            self.assertEqual(len(current_event["excerpt"]), 512)
            self.assertEqual(log_path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(Path(f"{log_path}.1").stat().st_mode & 0o777, 0o600)

    def test_disabled_logging_does_not_create_log_file(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            log_path = Path(directory) / "debug.jsonl"
            config = ModelProviderConfig(
                provider="openai-compatible",
                model="test-model",
                active=True,
                api_key_env=None,
                endpoint=None,
                parameters=ModelParameters(),
                debug_log_file=str(log_path),
            )
            client = ModelProviderClient(config)
            response_body = {
                "choices": [{"message": {"content": "ok", "role": "assistant"}}]
            }
            with patch(
                "app.model_client.urlopen",
                return_value=self.mock_api_response(response_body),
            ):
                client.complete([])

            self.assertFalse(log_path.exists())

    def test_debug_log_failures_are_reported(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            log_path = Path(directory) / "debug.jsonl"
            config = ModelProviderConfig(
                provider="openai-compatible",
                model="test-model",
                active=True,
                api_key_env=None,
                endpoint=None,
                parameters=ModelParameters(),
                debug_logging=True,
                debug_log_file=str(log_path),
            )
            client = ModelProviderClient(config)
            log_path.unlink()
            log_path.mkdir()
            response_body = {
                "choices": [{"message": {"content": "ok", "role": "assistant"}}]
            }
            with patch(
                "app.model_client.urlopen",
                return_value=self.mock_api_response(response_body),
            ):
                with self.assertRaises(OSError):
                    client.complete([])

    def test_debug_log_rejects_single_entry_larger_than_limit(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            log_path = Path(directory) / "debug.jsonl"
            config = ModelProviderConfig(
                provider="openai-compatible",
                model="test-model",
                active=True,
                api_key_env=None,
                endpoint=None,
                parameters=ModelParameters(),
                debug_logging=True,
                debug_log_file=str(log_path),
                debug_log_max_bytes=1,
            )
            client = ModelProviderClient(config)
            response_body = {
                "choices": [{"message": {"content": "ok", "role": "assistant"}}]
            }
            with patch(
                "app.model_client.urlopen",
                return_value=self.mock_api_response(response_body),
            ):
                with self.assertRaisesRegex(OSError, "maximum file size"):
                    client.complete([])

    def test_unavailable_debug_log_fails_client_creation(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            blocker = Path(directory) / "not-a-directory"
            blocker.write_text("block", encoding="utf-8")
            config = ModelProviderConfig(
                provider="openai-compatible",
                model="test-model",
                active=True,
                api_key_env=None,
                endpoint=None,
                parameters=ModelParameters(),
                debug_logging=True,
                debug_log_file=str(blocker / "debug.jsonl"),
            )

            with self.assertRaisesRegex(ModelConfigurationError, "debug log"):
                ModelProviderClient(config)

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
            with self.assertRaisesRegex(ModelRequestTimeout, "timed out"):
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
