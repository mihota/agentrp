"""Load and validate model-provider configuration."""

from __future__ import annotations

import logging
import math
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final
from urllib.parse import urlsplit

import yaml


DEFAULT_CONFIG_PATH: Final[Path] = (
    Path(__file__).resolve().parents[1] / "config.yml"
)
_LOGGER = logging.getLogger(__name__)
_MODEL_FIELDS: Final[frozenset[str]] = frozenset(
    {"provider", "model", "active", "api_key_env", "endpoint", "parameters"}
)
_PARAMETER_FIELDS: Final[frozenset[str]] = frozenset(
    {"temperature", "top_p", "max_tokens", "stream", "think"}
)
_ENVIRONMENT_VARIABLE_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"[A-Za-z_][A-Za-z0-9_]*"
)
_RUNTIME_FIELDS: Final[frozenset[str]] = frozenset(
    {
        "model_timeout_seconds",
        "debug_logging",
        "debug_log_file",
        "include_error_excerpt",
        "include_response_excerpt",
        "debug_log_max_bytes",
        "debug_log_backup_count",
        "retry_after_timeout",
    }
)


class ModelConfigurationError(ValueError):
    """Raised when model configuration is missing or invalid."""


@dataclass(frozen=True)
class ModelParameters:
    """Common optional model parameters explicitly set by the user."""

    temperature: float | None = None
    top_p: float | None = None
    max_tokens: int | None = None
    stream: bool | None = None
    think: bool | None = None

    def as_dict(self) -> dict[str, float | int | bool]:
        """Return only parameters explicitly present in the configuration."""
        values: dict[str, float | int | bool] = {}
        if self.temperature is not None:
            values["temperature"] = self.temperature
        if self.top_p is not None:
            values["top_p"] = self.top_p
        if self.max_tokens is not None:
            values["max_tokens"] = self.max_tokens
        if self.stream is not None:
            values["stream"] = self.stream
        if self.think is not None:
            values["think"] = self.think
        return values


@dataclass(frozen=True)
class ModelProviderConfig:
    """A fully validated provider/model entry from the YAML file."""

    provider: str
    model: str
    active: bool
    api_key_env: str | None
    endpoint: str | None
    parameters: ModelParameters
    model_timeout_seconds: float = 60.0
    debug_logging: bool = False
    debug_log_file: str = "~/.local/state/agentrp/agent-debug.log"
    include_error_excerpt: bool = True
    include_response_excerpt: bool = True
    debug_log_max_bytes: int = 1048576
    debug_log_backup_count: int = 3
    retry_after_timeout: str = "manual"


def load_model_config(path: str | Path = DEFAULT_CONFIG_PATH) -> ModelProviderConfig:
    """Load the first active model entry, rejecting invalid configuration."""
    config_path = Path(path)
    try:
        contents = config_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ModelConfigurationError(
            f"Could not read model configuration at {config_path}: {exc}."
        ) from exc

    try:
        document = yaml.safe_load(contents)
    except yaml.YAMLError as exc:
        raise ModelConfigurationError(
            f"Invalid YAML in model configuration at {config_path}: {exc}."
        ) from exc

    if not isinstance(document, Mapping):
        raise ModelConfigurationError("Model configuration must be a YAML object.")
    _reject_unknown_fields(document, {"runtime", "models"}, "configuration")

    runtime_value = document.get("runtime", {})
    if not isinstance(runtime_value, Mapping):
        raise ModelConfigurationError("'runtime' must be an object.")
    _reject_unknown_fields(runtime_value, _RUNTIME_FIELDS, "runtime")
    timeout_value = runtime_value.get("model_timeout_seconds", 60)
    if (
        isinstance(timeout_value, bool)
        or not isinstance(timeout_value, (int, float))
    ):
        raise ModelConfigurationError(
            "runtime field 'model_timeout_seconds' must be a positive finite number."
        )
    try:
        model_timeout_seconds = float(timeout_value)
    except OverflowError as exc:
        raise ModelConfigurationError(
            "runtime field 'model_timeout_seconds' must be a positive finite number."
        ) from exc
    if not math.isfinite(model_timeout_seconds) or model_timeout_seconds <= 0:
        raise ModelConfigurationError(
            "runtime field 'model_timeout_seconds' must be a positive finite number."
        )

    debug_logging = _runtime_boolean(runtime_value, "debug_logging", False)
    include_error_excerpt = _runtime_boolean(
        runtime_value, "include_error_excerpt", True
    )
    include_response_excerpt = _runtime_boolean(
        runtime_value, "include_response_excerpt", True
    )
    debug_log_file_value = runtime_value.get(
        "debug_log_file", "~/.local/state/agentrp/agent-debug.log"
    )
    if not isinstance(debug_log_file_value, str) or not debug_log_file_value.strip():
        raise ModelConfigurationError(
            "runtime field 'debug_log_file' must be a non-empty path."
        )
    debug_log_max_bytes = _runtime_positive_integer(
        runtime_value, "debug_log_max_bytes", 1048576
    )
    debug_log_backup_count = _runtime_positive_integer(
        runtime_value, "debug_log_backup_count", 3
    )
    retry_after_timeout = runtime_value.get("retry_after_timeout", "manual")
    if retry_after_timeout != "manual":
        raise ModelConfigurationError(
            "runtime field 'retry_after_timeout' must be 'manual'."
        )

    models_value = document.get("models")
    if not isinstance(models_value, list) or not models_value:
        raise ModelConfigurationError("'models' must be a non-empty list.")

    models = [
        _parse_model_entry(entry, index)
        for index, entry in enumerate(models_value, start=1)
    ]
    active_indices = [index for index, model in enumerate(models) if model.active]
    if not active_indices:
        raise ModelConfigurationError("At least one model must have 'active: true'.")

    selected_index = active_indices[0]
    if len(active_indices) > 1:
        later_active_count = len(active_indices) - 1
        entry_word = "entry" if later_active_count == 1 else "entries"
        _LOGGER.warning(
            "Multiple model configurations are active; using the first "
            "(entry %d) and ignoring %d later active %s.",
            selected_index + 1,
            later_active_count,
            entry_word,
        )
    selected_model = models[selected_index]
    return ModelProviderConfig(
        provider=selected_model.provider,
        model=selected_model.model,
        active=selected_model.active,
        api_key_env=selected_model.api_key_env,
        endpoint=selected_model.endpoint,
        parameters=selected_model.parameters,
        model_timeout_seconds=model_timeout_seconds,
        debug_logging=debug_logging,
        debug_log_file=debug_log_file_value.strip(),
        include_error_excerpt=include_error_excerpt,
        include_response_excerpt=include_response_excerpt,
        debug_log_max_bytes=debug_log_max_bytes,
        debug_log_backup_count=debug_log_backup_count,
        retry_after_timeout=retry_after_timeout,
    )


def _runtime_boolean(
    values: Mapping[object, object],
    field: str,
    default: bool,
) -> bool:
    value = values.get(field, default)
    if type(value) is not bool:
        raise ModelConfigurationError(f"runtime field '{field}' must be a boolean.")
    return value


def _runtime_positive_integer(
    values: Mapping[object, object],
    field: str,
    default: int,
) -> int:
    value = values.get(field, default)
    if type(value) is not int or value <= 0:
        raise ModelConfigurationError(
            f"runtime field '{field}' must be a positive integer."
        )
    return value


def _parse_model_entry(value: object, index: int) -> ModelProviderConfig:
    label = f"models entry {index}"
    if not isinstance(value, Mapping):
        raise ModelConfigurationError(f"{label} must be an object.")
    _reject_unknown_fields(value, _MODEL_FIELDS, label)

    provider = _required_non_empty_string(value, "provider", label)
    model = _required_non_empty_string(value, "model", label)
    active = value.get("active")
    if type(active) is not bool:
        raise ModelConfigurationError(f"{label} field 'active' must be a boolean.")

    api_key_env_value = value.get("api_key_env")
    if "api_key_env" in value:
        if (
            not isinstance(api_key_env_value, str)
            or _ENVIRONMENT_VARIABLE_PATTERN.fullmatch(api_key_env_value) is None
        ):
            raise ModelConfigurationError(
                f"{label} field 'api_key_env' must be a valid environment variable name."
            )
    api_key_env = api_key_env_value

    endpoint_value = value.get("endpoint")
    if "endpoint" in value:
        if not isinstance(endpoint_value, str) or not endpoint_value.strip():
            raise ModelConfigurationError(
                f"{label} field 'endpoint' must be a non-empty URL."
            )
        endpoint = endpoint_value.strip()
        try:
            parsed_endpoint = urlsplit(endpoint)
            hostname = parsed_endpoint.hostname
            port = parsed_endpoint.port
        except ValueError as exc:
            raise ModelConfigurationError(
                f"{label} field 'endpoint' must be a valid HTTP(S) URL."
            ) from exc
        if (
            parsed_endpoint.scheme not in {"http", "https"}
            or not hostname
            or (port is not None and not 1 <= port <= 65535)
            or parsed_endpoint.username is not None
            or parsed_endpoint.password is not None
        ):
            raise ModelConfigurationError(
                f"{label} field 'endpoint' must be an HTTP(S) URL without embedded credentials."
            )
    else:
        endpoint = None

    parameters_value = value.get("parameters", {})
    if not isinstance(parameters_value, Mapping):
        raise ModelConfigurationError(f"{label} field 'parameters' must be an object.")
    _reject_unknown_fields(parameters_value, _PARAMETER_FIELDS, f"{label} parameters")
    parameters = _parse_parameters(parameters_value, label)

    return ModelProviderConfig(
        provider=provider,
        model=model,
        active=active,
        api_key_env=api_key_env,
        endpoint=endpoint,
        parameters=parameters,
    )


def _parse_parameters(
    values: Mapping[object, object],
    label: str,
) -> ModelParameters:
    temperature_value = values.get("temperature")
    temperature: float | None = None
    if "temperature" in values:
        if (
            isinstance(temperature_value, bool)
            or not isinstance(temperature_value, (int, float))
        ):
            raise ModelConfigurationError(
                f"{label} parameter 'temperature' must be a finite non-negative number."
            )
        try:
            temperature = float(temperature_value)
        except OverflowError as exc:
            raise ModelConfigurationError(
                f"{label} parameter 'temperature' must be a finite non-negative number."
            ) from exc
        if not math.isfinite(temperature) or temperature < 0:
            raise ModelConfigurationError(
                f"{label} parameter 'temperature' must be a finite non-negative number."
            )

    top_p_value = values.get("top_p")
    top_p: float | None = None
    if "top_p" in values:
        if (
            isinstance(top_p_value, bool)
            or not isinstance(top_p_value, (int, float))
        ):
            raise ModelConfigurationError(
                f"{label} parameter 'top_p' must be greater than 0 and at most 1."
            )
        try:
            top_p = float(top_p_value)
        except OverflowError as exc:
            raise ModelConfigurationError(
                f"{label} parameter 'top_p' must be greater than 0 and at most 1."
            ) from exc
        if not math.isfinite(top_p) or not 0 < top_p <= 1:
            raise ModelConfigurationError(
                f"{label} parameter 'top_p' must be greater than 0 and at most 1."
            )

    max_tokens_value = values.get("max_tokens")
    max_tokens: int | None = None
    if "max_tokens" in values:
        if type(max_tokens_value) is not int or max_tokens_value <= 0:
            raise ModelConfigurationError(
                f"{label} parameter 'max_tokens' must be a positive integer."
            )
        max_tokens = max_tokens_value

    stream_value = values.get("stream")
    stream: bool | None = None
    if "stream" in values:
        if type(stream_value) is not bool:
            raise ModelConfigurationError(
                f"{label} parameter 'stream' must be a boolean."
            )
        stream = stream_value

    think_value = values.get("think")
    think: bool | None = None
    if "think" in values:
        if type(think_value) is not bool:
            raise ModelConfigurationError(
                f"{label} parameter 'think' must be a boolean."
            )
        think = think_value

    return ModelParameters(
        temperature=temperature,
        top_p=top_p,
        max_tokens=max_tokens,
        stream=stream,
        think=think,
    )


def _required_non_empty_string(
    values: Mapping[object, object],
    field: str,
    label: str,
) -> str:
    value = values.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ModelConfigurationError(
            f"{label} field '{field}' must be a non-empty string."
        )
    return value.strip()


def _reject_unknown_fields(
    values: Mapping[object, object],
    allowed_fields: set[str] | frozenset[str],
    label: str,
) -> None:
    unknown_fields = sorted(
        (key for key in values if not isinstance(key, str) or key not in allowed_fields),
        key=str,
    )
    if unknown_fields:
        raise ModelConfigurationError(
            f"{label} contains unknown field(s): "
            f"{', '.join(str(field) for field in unknown_fields)}."
        )


def get_api_key(
    config: ModelProviderConfig,
    environ: Mapping[str, str] | None = None,
) -> str | None:
    """Resolve the configured secret without storing it in the YAML model."""
    if config.api_key_env is None:
        return None

    environment = os.environ if environ is None else environ
    api_key = environment.get(config.api_key_env)
    if api_key is None or not api_key.strip():
        raise ModelConfigurationError(
            f"Environment variable '{config.api_key_env}' is required and must not be empty."
        )
    return api_key
