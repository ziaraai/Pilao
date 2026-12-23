"""Where our requests may go: shared by every call to a model (text, embeddings and voice)."""

from typing import Any

from app.core.config import get_settings


def provider_choice() -> dict[str, Any]:
    """Only providers that keep nothing of our clients' documents (privacy policy, docs/09).

    Through OpenRouter, ``data_collection: deny`` excludes every provider that stores the
    requests or may train on them; ``zdr`` keeps only zero-retention endpoints (stricter:
    some models have none). OpenRouter rejects an unknown value, so the option is enforced,
    not a wish.
    """
    s = get_settings()
    provider: dict[str, Any] = {}
    if s.llm_deny_data_collection:
        provider["data_collection"] = "deny"
    if s.llm_zero_data_retention:
        provider["zdr"] = True
    return provider


def provider_routing(model: str) -> dict[str, Any]:
    """The same, as LiteLLM passes it on to OpenRouter."""
    provider = provider_choice() if model.startswith("openrouter/") else {}
    return {"extra_body": {"provider": provider}} if provider else {}
