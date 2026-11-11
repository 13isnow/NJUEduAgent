"""Small shared helpers for the configured OpenAI-compatible gateway."""

from __future__ import annotations

import json
from urllib.request import Request, urlopen

MODEL_PREFERENCES = ("gpt-5.4", "gpt-5.2", "gpt-4.1", "gpt-4o", "gpt-4o-mini")


def list_model_ids(api_key: str, base_url: str) -> set[str]:
    """Return model IDs visible through the configured gateway."""
    request = Request(
        f"{base_url.rstrip('/')}/models",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Accept": "application/json",
            "User-Agent": "NJUEduAgent/0.1",
        },
    )
    with urlopen(request, timeout=20) as response:
        payload = json.load(response)
    return {
        item.get("id", "")
        for item in payload.get("data", [])
        if isinstance(item, dict) and item.get("id")
    }


def resolve_chat_model(api_key: str, base_url: str, configured: str = "") -> str:
    """Resolve an explicit or gateway-advertised general-purpose GPT model."""
    if configured.strip():
        return configured.strip()
    available = list_model_ids(api_key, base_url)
    for model in MODEL_PREFERENCES:
        if model in available:
            return model
    excluded = ("audio", "embedding", "image", "realtime", "search", "transcribe", "tts")
    candidates = sorted(
        model
        for model in available
        if model.lower().startswith("gpt")
        and not any(term in model.lower() for term in excluded)
    )
    if not candidates:
        msg = "The gateway returned no general-purpose GPT model; set OPENAI_MODEL."
        raise RuntimeError(msg)
    return candidates[-1]
