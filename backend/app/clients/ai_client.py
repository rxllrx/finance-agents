import os
from pathlib import Path
from typing import Literal

import anthropic
import openai
from dotenv import load_dotenv
from langsmith.wrappers import wrap_openai
from openai import OpenAI
from openai.types.responses import Response, ResponseInputParam, ToolParam

from app.constants.api import DEEPSEEK_BASE_URL

load_dotenv(Path(__file__).resolve().parents[2] / ".env")


class ModelConfigurationError(Exception):
    """The model API key is not configured."""


class ModelAuthenticationError(Exception):
    """The service rejected the key: invalid, expired, or without permission."""


class ModelConnectionError(Exception):
    """Cannot reach the model service: network down, wrong domain or address, etc."""


class ModelTimeoutError(Exception):
    """The request was sent, but the model service did not respond within the wait limit."""


class ModelServiceError(Exception):
    """The model service returned another error, such as rate limiting (429) or a server error (5xx)."""


def _get_model_provider():
    model_provider = os.environ.get("MODEL_PROVIDER", "openai").strip().lower()
    if model_provider not in {"openai", "deepseek", "anthropic"}:
        raise ModelConfigurationError(
            "MODEL_PROVIDER must be openai, deepseek or anthropic"
        )
    return model_provider


def _get_client(model_provider="openai"):
    """Creates a client for the selected model service."""
    api_key_name = (
        "OPENAI_API_KEY" if model_provider == "openai" else "DEEPSEEK_API_KEY"
    )
    api_key = os.environ.get(api_key_name, "").strip()
    if not api_key:
        raise ModelConfigurationError(f"{api_key_name} is not configured")
    return OpenAI(
        api_key=api_key,
        base_url=DEEPSEEK_BASE_URL if model_provider == "deepseek" else None,
        timeout=120.0,
        max_retries=1,
    )


def _get_anthropic_client():
    """Creates a client for the Anthropic Messages API with the same limits as _get_client."""
    api_key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if not api_key:
        raise ModelConfigurationError("ANTHROPIC_API_KEY is not configured")
    return anthropic.Anthropic(api_key=api_key, timeout=120.0, max_retries=1)


def _request_anthropic_response(system_prompt, user_message):
    """Sends one Messages API request and returns the text of the reply."""
    client = _get_anthropic_client()
    response = client.messages.create(
        model=os.environ.get("ANTHROPIC_MODEL", "claude-opus-5-5"),
        max_tokens=16000,
        system=system_prompt,
        messages=[{"role": "user", "content": user_message}],
        output_config={"effort": "high"},
    )
    # The reply is a list of blocks; thinking blocks carry no answer text.
    response_text = "".join(
        block.text for block in response.content if block.type == "text"
    ).strip()
    # Claude sometimes wraps the JSON answer in a Markdown code fence, which the
    # callers' json.loads rejects, so the fence is removed here.
    if response_text.startswith("```"):
        response_text = (
            response_text.removeprefix("```json")
            .removeprefix("```")
            .removesuffix("```")
            .strip()
        )
    return response_text


def send_message_with_tools(
    messages: ResponseInputParam,
    tools: list[ToolParam],
    *,
    client: OpenAI | None = None,
    model: str = "gpt-6.1-sol",
    tool_choice: Literal["auto", "none"] = "auto",
    instructions: str | None = None,
) -> Response:
    if client is None:
        client = wrap_openai(_get_client())
    try:
        response = client.responses.create(
            model=model,
            input=messages,
            tools=tools,
            tool_choice=tool_choice,
            instructions=instructions,
        )
    except (openai.AuthenticationError, openai.PermissionDeniedError) as error:
        raise ModelAuthenticationError(
            f"The model service rejected authentication ({error.status_code})"
        ) from error
    except openai.APITimeoutError as error:
        raise ModelTimeoutError("The request timed out") from error
    except openai.APIConnectionError as error:
        raise ModelConnectionError("The connection failed") from error
    except openai.APIStatusError as error:
        raise ModelServiceError(
            f"The model service returned an error ({error.status_code})"
        ) from error
    return response


def request_model_response(system_prompt, user_message):
    """Sends the prompt and user message and returns the raw model text; the caller parses it."""
    model_provider = _get_model_provider()

    try:
        if model_provider == "anthropic":
            return _request_anthropic_response(system_prompt, user_message)

        client = _get_client(model_provider)
        # OpenAI and DeepSeek use the Responses API; DeepSeek serves it at its base URL plus /responses.
        if model_provider == "deepseek":
            response = client.responses.create(
                model=os.environ.get("DEEPSEEK_MODEL", "deepseek-flash"),
                instructions=system_prompt,
                input=user_message,
                reasoning={"effort": "high"},
            )
        else:
            response = client.responses.create(
                model=os.environ.get("OPENAI_MODEL", "gpt-6.1-sol"),
                instructions=system_prompt,
                input=user_message,
                reasoning={"effort": "medium"},
            )
    # The anthropic package names its errors the same way as the openai package.
    except (
        openai.AuthenticationError,
        openai.PermissionDeniedError,
        anthropic.AuthenticationError,
        anthropic.PermissionDeniedError,
    ) as error:
        raise ModelAuthenticationError(
            f"The model service rejected authentication ({error.status_code})"
        ) from error
    except (openai.APITimeoutError, anthropic.APITimeoutError) as error:
        raise ModelTimeoutError("The request timed out") from error
    except (openai.APIConnectionError, anthropic.APIConnectionError) as error:
        raise ModelConnectionError("The connection failed") from error
    # Fallback: other HTTP errors (429, 5xx, etc.); must come after the authentication branch
    except (openai.APIStatusError, anthropic.APIStatusError) as error:
        raise ModelServiceError(
            f"The model service returned an error ({error.status_code})"
        ) from error

    return response.output_text
