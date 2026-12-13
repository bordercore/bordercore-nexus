"""Provider catalog and error handling tests without database or live API access."""

import json
from unittest.mock import Mock

import pytest
import requests

from lumen import generation
from lumen.generation import UserError, checked_response, model_catalog


def response_with(body, status=400):
    response = requests.Response()
    response.status_code = status
    response._content = json.dumps(body).encode()
    return response


@pytest.mark.parametrize(
    "provider, model, effort, expected",
    [
        ("openai", "gpt-6.3-astra", "max", {"reasoning_effort": "max"}),
        ("openai", "gpt-5.4", "none", {"reasoning_effort": "none"}),
        ("anthropic", "claude-fable-5-2", "high", {"output_config": {"effort": "high"}}),
        ("openrouter", "example/model", "low", {"reasoning": {"effort": "low"}}),
        ("openai", "gpt-5.5-pro", "medium", {"reasoning": {"effort": "medium"}}),
        ("openai", "gpt-5.3-codex", "", {}),
    ],
)
@pytest.mark.parametrize("accuracy_only", [True, False])
def test_provider_effort(monkeypatch, provider, model, effort, expected, accuracy_only):
    monkeypatch.setattr(generation, "api_key", lambda _: "synthetic")
    response = {
        "content": [{"type": "text", "text": "answer"}],
        "choices": [{"finish_reason": "stop", "message": {"content": "answer"}}],
        "output": [
            {"type": "reasoning"},
            {"type": "message", "content": [{"type": "output_text", "text": "answer"}]},
        ],
        "status": "completed",
    }
    post = Mock(return_value=response_with(response, 200))
    monkeypatch.setattr(requests, "post", post)
    settings = {"provider": provider, "model": model, "reasoning_effort": effort}
    assert generation.generate({}, settings, accuracy_only=accuracy_only) == "answer"
    payload = post.call_args.kwargs["json"]
    keys = {"reasoning_effort", "reasoning", "output_config"}
    assert {k: payload[k] for k in keys if k in payload} == expected
    if model in {"gpt-5.5-pro", "gpt-5.3-codex"}:
        assert post.call_args.args[0].endswith("/responses")
        assert payload["store"] is False
        assert payload["max_output_tokens"] == (4000 if accuracy_only else 20000)
        assert "messages" not in payload
    elif provider != "anthropic":
        assert post.call_args.args[0].endswith("/chat/completions")


def test_responses_rejects_truncated_lesson(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    body = {"status": "incomplete", "incomplete_details": {"reason": "max_output_tokens"}}
    monkeypatch.setattr(requests, "post", Mock(return_value=response_with(body, 200)))
    with pytest.raises(UserError, match="20,000-token output limit"):
        generation.generate({}, {"provider": "openai", "model": "gpt-5.4-pro"})


def test_openrouter_efforts_use_catalog_metadata(monkeypatch):
    body = {"data": [
        {"id": "example/required", "reasoning": {"mandatory": True, "supported_efforts": None}},
        {"id": "example/limited", "reasoning": {"supported_efforts": ["high", "low"]}},
        {"id": "example/unsupported"},
    ]}
    monkeypatch.setattr(requests, "get", Mock(return_value=response_with(body, 200)))
    assert generation.reasoning_efforts("openrouter", "example/limited") == ("low", "high")
    assert "none" not in generation.reasoning_efforts("openrouter", "example/required")
    assert generation.reasoning_efforts("openrouter", "example/unsupported") == ()


@pytest.mark.parametrize("live", [True, False])
def test_openai_catalog_includes_astra_63(monkeypatch, live):
    if live:
        monkeypatch.setenv("OPENAI_API_KEY", "test-key")
        response = response_with({"data": [{"id": "gpt-6.3-astra"}]}, status=200)
        monkeypatch.setattr(requests, "get", lambda *args, **kwargs: response)
    else:
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    models = model_catalog("openai")["models"]
    astra = next(m for m in models if m["id"] == "gpt-6.3-astra")
    assert astra["reasoning_efforts"] == ["low", "medium", "high", "xhigh", "max"]
    assert [model["id"] for model in models].count("gpt-6.3-astra") == 1
    assert not any(model["id"].startswith(("gpt-4", "chatgpt-4")) for model in models)


@pytest.mark.parametrize(
    "provider, removed, kept",
    [
        (
            "anthropic",
            ["claude-sonnet-4-6", "claude-haiku-4-5-20251001", "claude-opus-4-8"],
            ["claude-fable-5-2", "claude-sonnet-5-5"],
        ),
        (
            "openai",
            [
                "gpt-4", "gpt-4-turbo", "gpt-4.1-mini-2025-04-14", "gpt-4.5-preview",
                "gpt-4o", "gpt-4o-mini", "chatgpt-4o-latest",
                "gpt-6.3-astra-healthcare", "gpt-6.1-sol-healthcare",
                "gpt-live-1", "gpt-live-1.1",
            ],
            ["gpt-5.4", "gpt-6.3-astra", "o4-mini"],
        ),
        (
            "openrouter",
            [
                "anthropic/claude-opus-4", "anthropic/claude-sonnet-4.6:batch",
                "openai/gpt-4o", "openai/gpt-4.1-nano:batch",
                "openai/gpt-6.3-astra-healthcare:batch",
                "openai/gpt-live-1.1",
            ],
            ["anthropic/claude-opus-5.5", "example/model-healthcare", "openai/gpt-6.3-astra"],
        ),
    ],
)
def test_live_catalog_excludes_removed_models(monkeypatch, provider, removed, kept):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    response = response_with({"data": [{"id": m} for m in removed + kept]}, status=200)
    monkeypatch.setattr(requests, "get", lambda *args, **kwargs: response)
    assert [m["id"] for m in model_catalog(provider)["models"]] == kept


@pytest.mark.parametrize(
    "provider, snapshots, kept",
    [
        (
            "openai",
            ["gpt-5.4-2026-03-05", "gpt-5.5-pro-2026-04-23", "o3-2025-04-16"],
            ["gpt-5.4", "gpt-5.5-pro", "gpt-6.3-astra", "o3"],
        ),
        (
            "openrouter",
            ["openai/gpt-5.4-2026-03-05:batch"],
            ["example/model-2026-03-05", "openai/gpt-5.4:batch"],
        ),
    ],
)
def test_catalog_hides_only_openai_snapshots(monkeypatch, provider, snapshots, kept):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    response = response_with({"data": [{"id": m} for m in snapshots + kept]}, status=200)
    monkeypatch.setattr(requests, "get", lambda *args, **kwargs: response)
    assert [m["id"] for m in model_catalog(provider)["models"]] == kept


def test_anthropic_fallback_excludes_claude_4(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    models = {m["id"] for m in model_catalog("anthropic")["models"]}
    assert "claude-sonnet-5-5" in models
    assert models.isdisjoint({"claude-sonnet-4-6", "claude-haiku-4-5"})


def test_anthropic_insufficient_credit_explains_billing():
    response = response_with({
        "type": "error",
        "error": {
            "type": "invalid_request_error",
            "message": "Your credit balance is too low to access the Anthropic API. private-detail",
        },
    })
    with pytest.raises(UserError) as error:
        checked_response(response, "Anthropic")
    assert error.value.status == 502
    assert "Add credits" in str(error.value)
    assert "Plans & Billing" in str(error.value)
    assert "private-detail" not in str(error.value)
    assert "credentials" not in str(error.value)


@pytest.mark.parametrize("body", [
    None,
    [],
    {"error": None},
    {"error": "private-detail"},
    {"error": {"type": "invalid_request_error", "message": None}},
    {"error": {"type": "invalid_request_error", "message": "private-detail"}},
    {"error": {"type": "other", "message": "Your credit balance is too low"}},
])
def test_other_anthropic_errors_keep_safe_fallback(body):
    with pytest.raises(UserError, match=r"Anthropic: HTTP 400 \(request failed\)") as error:
        checked_response(response_with(body), "Anthropic")
    assert error.value.status == 502
    assert "private-detail" not in str(error.value)


def test_non_json_error_keeps_safe_fallback():
    response = response_with(None)
    response._content = b"<html>private-detail</html>"
    with pytest.raises(UserError, match="Anthropic: HTTP 400") as error:
        checked_response(response, "Anthropic")
    assert "private-detail" not in str(error.value)


def test_successful_response_is_unchanged():
    body = {"content": [{"type": "text", "text": "lesson"}]}
    assert checked_response(response_with(body, status=200), "Anthropic") == body
