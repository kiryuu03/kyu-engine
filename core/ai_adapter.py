
import os
from typing import Dict, Any

try:
    from .providers.openai_adapter import call as openai_call
    from .providers.gemini_adapter import call as gemini_call
    from .providers.claude_adapter import call as claude_call
except ImportError:
    from providers.openai_adapter import call as openai_call
    from providers.gemini_adapter import call as gemini_call
    from providers.claude_adapter import call as claude_call


SUPPORTED_MODELS = {
    "ChatGPT": {
        "provider": "OpenAI",
        "role": "Planning, coordination and analysis"
    },
    "Gemini": {
        "provider": "Google",
        "role": "Strategy, creativity and research"
    },
    "Claude": {
        "provider": "Anthropic",
        "role": "Independent review, criticism and risk analysis"
    }
}

LIVE_ADAPTERS = {
    "ChatGPT": openai_call,
    "Gemini": gemini_call,
    "Claude": claude_call
}


def normalize_model_name(model_name):
    name = model_name.strip().lower()

    aliases = {
        "gpt": "ChatGPT",
        "openai": "ChatGPT",
        "chatgpt": "ChatGPT",
        "gemini": "Gemini",
        "google": "Gemini",
        "claude": "Claude",
        "anthropic": "Claude"
    }

    if name not in aliases:
        raise ValueError("Unsupported model: " + model_name)

    return aliases[name]


def mock_call(model_name, prompt, stage):
    model = normalize_model_name(model_name)
    profile = SUPPORTED_MODELS[model]

    return {
        "model": model,
        "provider": profile["provider"],
        "stage": stage,
        "mode": "mock",
        "status": "simulated",
        "response": (
            "[MOCK SIMULATION]\n"
            "Model: " + model + "\n"
            "Role: " + profile["role"] + "\n"
            "Prompt received: " + str(bool(prompt)) + "\n"
            "This is not a real AI response."
        )
    }


def call_model(model_name, prompt, stage=1, mode="mock"):
    model = normalize_model_name(model_name)
    selected_mode = mode.strip().lower()

    if selected_mode == "mock":
        return mock_call(model, prompt, stage)

    if selected_mode != "live":
        raise ValueError("Mode must be mock or live.")

    if os.getenv("KIU_LIVE_ENABLED", "").lower() != "true":
        raise PermissionError("LIVE mode is disabled.")

    if os.getenv("KIU_ALLOW_API_COSTS", "").lower() != "true":
        raise PermissionError("API cost permission is disabled.")

    try:
        response = LIVE_ADAPTERS[model](prompt)

        return {
            "model": model,
            "provider": SUPPORTED_MODELS[model]["provider"],
            "stage": stage,
            "mode": "live",
            "status": "success",
            "response": response
        }

    except Exception as error:
        return {
            "model": model,
            "provider": SUPPORTED_MODELS[model]["provider"],
            "stage": stage,
            "mode": "live",
            "status": "error",
            "response": type(error).__name__ + ": " + str(error)
        }


def run_all_mock(prompt, stage=1):
    return [
        call_model(model, prompt, stage, "mock")
        for model in SUPPORTED_MODELS
    ]


def get_available_models():
    return SUPPORTED_MODELS.copy()
