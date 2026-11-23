"""Provider error handling tests without database or live API access."""

import json

import pytest
import requests

from lumen.generation import UserError, checked_response


def response_with(body, status=400):
    response = requests.Response()
    response.status_code = status
    response._content = json.dumps(body).encode()
    return response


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
