import os
from collections.abc import Sequence

import anthropic
import openai
from langchain.chat_models import init_chat_model
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.runnables import Runnable

from app.clients.ai_client import (
    ModelAuthenticationError,
    ModelConfigurationError,
    ModelConnectionError,
    ModelServiceError,
    ModelTimeoutError,
)
from app.constants.api import DEEPSEEK_BASE_URL

MODEL_TIMEOUT_SECONDS = 120
MAXIMUM_RETRY_COUNT = 1
# "ephemeral" is the only cache type; an entry lives 5 minutes after its last use.
PROMPT_CACHE_CONTROL = {"type": "ephemeral"}


def get_model_provider() -> str:
    """Read MODEL_PROVIDER from the environment: openai, deepseek or anthropic."""
    model_provider = os.environ.get("MODEL_PROVIDER", "openai").strip().lower()
    if model_provider not in {"openai", "deepseek", "anthropic"}:
        raise ModelConfigurationError(
            "MODEL_PROVIDER must be openai, deepseek or anthropic"
        )
    return model_provider


def get_model_name() -> str:
    """Return the model the current provider uses, from its environment variable or the default."""
    model_provider = get_model_provider()
    if model_provider == "anthropic":
        return os.environ.get("ANTHROPIC_MODEL", "claude-opus-5-5")
    if model_provider == "deepseek":
        return os.environ.get("DEEPSEEK_MODEL", "deepseek-flash")
    return os.environ.get("OPENAI_MODEL", "gpt-6-astra")


def get_model():
    # The provider follows MODEL_PROVIDER. The agent has run on Anthropic since
    # 5 December 2026, which is the provider its evaluation, prompt caching and
    # cost estimate were measured on; OpenAI and DeepSeek stay selectable.
    model_provider = get_model_provider()
    if model_provider == "anthropic":
        api_key_name = "ANTHROPIC_API_KEY"
    elif model_provider == "deepseek":
        api_key_name = "DEEPSEEK_API_KEY"
    else:
        api_key_name = "OPENAI_API_KEY"

    api_key = os.environ.get(api_key_name, "").strip()
    if not api_key:
        raise ModelConfigurationError(f"{api_key_name} is not configured")

    if model_provider == "anthropic":
        # langchain-anthropic calls the Anthropic Messages API. Thinking and effort
        # are left at the model's defaults.
        return init_chat_model(
            model=get_model_name(),
            model_provider="anthropic",
            api_key=api_key,
            max_retries=MAXIMUM_RETRY_COUNT,
            timeout=MODEL_TIMEOUT_SECONDS,
            # Prompt caching: every request asks the API to cache the prompt up to
            # its last block. The next model call of the same run sends the same
            # beginning (tools, system prompt, earlier messages and tool results),
            # which is then read from the cache at a fraction of the input price.
            model_kwargs={"cache_control": PROMPT_CACHE_CONTROL},
        )

    base_url = DEEPSEEK_BASE_URL if model_provider == "deepseek" else None

    # DeepSeek is reached through its OpenAI-compatible endpoint, as in ai_client.py.
    chat_model = init_chat_model(
        model=get_model_name(),
        model_provider="openai",
        api_key=api_key,
        base_url=base_url,
        use_responses_api=True,
        max_retries=MAXIMUM_RETRY_COUNT,
        timeout=MODEL_TIMEOUT_SECONDS,
    )

    return chat_model


def get_no_tool_choice() -> str | dict:
    """Return the tool_choice value that forbids tool requests for the current provider.

    OpenAI and DeepSeek take the text "none". langchain-anthropic reads any other
    text as the name of a tool to force, so Anthropic needs the dictionary form.
    """
    if get_model_provider() == "anthropic":
        return {"type": "none"}
    return "none"


def invoke_model(model: Runnable, messages: Sequence[BaseMessage]) -> AIMessage:
    """Calls the model once and maps provider errors to the exceptions the HTTP layer already handles."""
    try:
        return model.invoke(messages)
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
    # APITimeoutError is a subclass of APIConnectionError, so it must be caught first.
    except (openai.APITimeoutError, anthropic.APITimeoutError) as error:
        raise ModelTimeoutError("The request timed out") from error
    except (openai.APIConnectionError, anthropic.APIConnectionError) as error:
        raise ModelConnectionError("The connection failed") from error
    except (openai.APIStatusError, anthropic.APIStatusError) as error:
        raise ModelServiceError(
            f"The model service returned an error ({error.status_code})"
        ) from error
