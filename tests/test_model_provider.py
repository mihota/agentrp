from __future__ import annotations

import logging
import tempfile
import unittest
from pathlib import Path

from app.model_provider import (
    DEFAULT_CONFIG_PATH,
    ModelConfigurationError,
    ModelProviderConfig,
    load_model_config,
)
from app.model_client import create_model_client


class ModelProviderConfigTests(unittest.TestCase):
    def load_yaml(self, contents: str) -> ModelProviderConfig:
        temporary_file = tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            suffix=".yml",
            delete=False,
        )
        self.addCleanup(Path(temporary_file.name).unlink, missing_ok=True)
        with temporary_file:
            temporary_file.write(contents)
        return load_model_config(temporary_file.name)

    def test_default_configuration_targets_openrouter_free_model(self) -> None:
        config = load_model_config()

        self.assertEqual(DEFAULT_CONFIG_PATH.name, "config.yml")
        self.assertEqual(
            DEFAULT_CONFIG_PATH.parent,
            Path(__file__).resolve().parents[1],
        )
        self.assertEqual(config.provider, "openai-compatible")
        self.assertEqual(config.model, "nvidia/nemotron-3.5-lightning:free")
        self.assertEqual(config.endpoint, "https://openrouter.ai/api/v1")
        self.assertEqual(config.api_key_env, "OPENROUTER_API_KEY")
        self.assertTrue(config.active)

    def test_first_active_entry_wins_and_later_active_entries_are_reported(self) -> None:
        contents = """\
models:
  - provider: openai-compatible
    model: first
    active: true
    parameters:
      temperature: 0.2
      top_p: 0.9
      max_tokens: 2048
      stream: false
      think: true
  - provider: openai-compatible
    model: second
    active: true
"""
        with self.assertLogs("app.model_provider", level=logging.WARNING) as logs:
            config = self.load_yaml(contents)

        self.assertEqual(config.model, "first")
        self.assertEqual(
            config.parameters.as_dict(),
            {
                "temperature": 0.2,
                "top_p": 0.9,
                "max_tokens": 2048,
                "stream": False,
                "think": True,
            },
        )
        self.assertIn("ignoring 1 later active entry", logs.output[0])

        def test_runtime_model_timeout_is_loaded_and_validated(self) -> None:
                config = self.load_yaml(
                        """\
runtime:
    model_timeout_seconds: 12.5
models:
    - provider: openai-compatible
        model: test
        active: true
"""
                )

                self.assertEqual(config.model_timeout_seconds, 12.5)
                self.assertFalse(config.debug_logging)
                self.assertEqual(config.debug_log_file, "~/.local/state/agentrp/agent-debug.log")
                self.assertEqual(config.debug_log_max_bytes, 1048576)
                self.assertEqual(config.debug_log_backup_count, 3)

                for value in ("true", "0", "-1", ".nan", ".inf", "'invalid'"):
                        contents = f"""\
runtime:
    model_timeout_seconds: {value}
models:
    - provider: openai-compatible
        model: test
        active: true
"""
                        with self.subTest(value=value), self.assertRaisesRegex(
                                ModelConfigurationError, "model_timeout_seconds"
                        ):
                                self.load_yaml(contents)

        def test_unknown_runtime_fields_are_rejected(self) -> None:
                with self.assertRaisesRegex(ModelConfigurationError, "unknown field"):
                        self.load_yaml(
                                """\
runtime:
    retry: true
models:
    - provider: openai-compatible
        model: test
        active: true
"""
                        )

    def test_stream_and_think_must_be_boolean(self) -> None:
        invalid_parameters = (
            "stream: null",
            "stream: 1",
            "think: null",
            "think: 'false'",
        )
        for invalid_parameter in invalid_parameters:
            contents = f"""\
models:
  - provider: ollama
    model: x
    active: true
    parameters:
      {invalid_parameter}
"""
            with self.subTest(parameter=invalid_parameter), self.assertRaises(
                ModelConfigurationError
            ):
                self.load_yaml(contents)

    def test_invalid_configuration_is_rejected(self) -> None:
        invalid_configurations = (
            "models: [\n",
            "other: []\n",
            "models: []\n",
            "models:\n  - provider: openai-compatible\n    model: x\n    active: false\n",
            """\
models:
  - provider: openai-compatible
    model: x
    active: true
    unexpected: value
""",
            """\
models:
  - provider: openai-compatible
    model: x
    active: true
    parameters:
      max_tokens: true
""",
            """\
models:
  - provider: openai-compatible
    model: x
    active: true
    parameters:
      temperature: null
""",
            """\
models:
  - provider: openai-compatible
    model: x
    active: true
    endpoint: null
""",
        )
        for contents in invalid_configurations:
            with self.subTest(contents=contents), self.assertRaises(
                ModelConfigurationError
            ):
                self.load_yaml(contents)

    def test_invalid_parameter_ranges_and_endpoint_are_rejected(self) -> None:
        invalid_entries = (
            "temperature: -0.1",
            "top_p: 0",
            "top_p: 1.1",
            "max_tokens: 0",
        )
        for invalid_parameter in invalid_entries:
            contents = f"""\
models:
  - provider: openai-compatible
    model: x
    active: true
    parameters:
      {invalid_parameter}
"""
            with self.subTest(parameter=invalid_parameter), self.assertRaises(
                ModelConfigurationError
            ):
                self.load_yaml(contents)

        with self.assertRaisesRegex(ModelConfigurationError, "HTTP\\(S\\) URL"):
            self.load_yaml(
                """\
models:
  - provider: openai-compatible
    model: x
    active: true
    endpoint: file:///tmp/api
"""
            )

    def test_runtime_debug_and_rotation_values_are_validated(self) -> None:
        invalid_runtime_settings = (
            "debug_logging: 'false'",
            "debug_log_file: ''",
            "include_error_excerpt: 1",
            "include_response_excerpt: null",
            "debug_log_max_bytes: 0",
            "debug_log_max_bytes: true",
            "debug_log_backup_count: -1",
            "retry_after_timeout: automatic",
        )
        for setting in invalid_runtime_settings:
            contents = f"""\
runtime:
  {setting}
models:
  - provider: openai-compatible
    model: test
    active: true
"""
            with self.subTest(setting=setting), self.assertRaises(
                ModelConfigurationError
            ):
                self.load_yaml(contents)
        with self.assertRaisesRegex(ModelConfigurationError, "valid HTTP\\(S\\) URL"):
            self.load_yaml(
                """\
models:
  - provider: openai-compatible
    model: x
    active: true
    endpoint: http://[
"""
            )
        with self.assertRaisesRegex(ModelConfigurationError, "valid HTTP\\(S\\) URL"):
            self.load_yaml(
                """\
models:
  - provider: openai-compatible
    model: x
    active: true
    endpoint: http://localhost:70000/v1
"""
            )

    def test_missing_or_empty_api_key_fails_before_client_creation(self) -> None:
        config = self.load_yaml(
            """\
models:
  - provider: openai-compatible
    model: x
    active: true
    api_key_env: TEST_MODEL_KEY
"""
        )
        for environment in ({}, {"TEST_MODEL_KEY": ""}, {"TEST_MODEL_KEY": "  "}):
            with self.subTest(environment=environment), self.assertRaisesRegex(
                ModelConfigurationError, "TEST_MODEL_KEY"
            ):
                create_model_client(config, environ=environment)
        client = create_model_client(
            config,
            environ={"TEST_MODEL_KEY": "resolved-secret"},
        )
        self.assertEqual(client.api_key, "resolved-secret")

    def test_unknown_selected_provider_does_not_fall_back(self) -> None:
        config = self.load_yaml(
            """\
models:
  - provider: unsupported
    model: x
    active: true
  - provider: openai-compatible
    model: fallback
    active: false
"""
        )
        self.assertEqual(config.provider, "unsupported")
        with self.assertRaisesRegex(ModelConfigurationError, "No adapter"):
            create_model_client(config, environ={})

    def test_entries_without_auth_can_create_a_client(self) -> None:
        config = self.load_yaml(
            """\
models:
  - provider: openai-compatible
    model: local-model
    active: true
    endpoint: http://localhost:8000/v1
"""
        )

        client = create_model_client(config, environ={})

        self.assertIsNone(client.api_key)
        self.assertEqual(client.endpoint, "http://localhost:8000/v1")


if __name__ == "__main__":
    unittest.main()
