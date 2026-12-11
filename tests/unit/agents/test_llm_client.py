"""Unit tests for the Anthropic Messages API client (P0)."""

from __future__ import annotations

import base64
import json

import pytest

from p2s.agents.llm_client import (
    APIError,
    ConfigError,
    ImageInput,
    LLMClient,
    MalformedResponseError,
    MissingCredentialsError,
    TransportError,
    _messages_endpoint,
)

ENV = {
    "ANTHROPIC_BASE_URL": "https://example.invalid",
    "ANTHROPIC_AUTH_TOKEN": "test-token-value",
}

OK_BODY = json.dumps(
    {"model": "gpt-6-luna", "content": [{"type": "text", "text": "OK"}],
     "usage": {"input_tokens": 3, "output_tokens": 1}}
).encode()


def _client(transport, **kwargs):
    kwargs.setdefault("role", "scene_coordinator")
    kwargs.setdefault("environ", ENV)
    kwargs.setdefault("backoff_s", 0.0)
    return LLMClient(transport=transport, **kwargs)


def test_missing_base_url_raises_typed_error():
    with pytest.raises(MissingCredentialsError) as info:
        LLMClient(role="scene_coordinator", environ={"ANTHROPIC_AUTH_TOKEN": "x"})
    assert info.value.kind == "missing_credentials"


def test_missing_token_raises_typed_error():
    with pytest.raises(MissingCredentialsError):
        LLMClient(role="scene_coordinator", environ={"ANTHROPIC_BASE_URL": "https://x"})


def test_unknown_role_is_config_error():
    with pytest.raises(ConfigError):
        LLMClient(role="nope", environ=ENV)


def test_model_mapping_from_config():
    assert _client(lambda *a: (200, OK_BODY)).model == "gpt-6-luna"
    assert _client(lambda *a: (200, OK_BODY), role="object_author").model == "mimo-v2.6-pro"


@pytest.mark.parametrize("base,expected", [
    ("https://api.anthropic.com", "https://api.anthropic.com/v1/messages"),
    ("https://api.anthropic.com/", "https://api.anthropic.com/v1/messages"),
    ("https://proxy/v1", "https://proxy/v1/messages"),
    ("https://proxy/v1/messages", "https://proxy/v1/messages"),
])
def test_endpoint_normalization(base, expected):
    assert _messages_endpoint(base) == expected


def test_payload_encodes_images_as_base64_blocks():
    client = _client(lambda *a: (200, OK_BODY))
    images = [ImageInput.from_bytes(b"\x89PNG-one"), ImageInput.from_bytes(b"\x89PNG-two", "image/jpeg")]
    payload = client.build_payload("look", images=images, system="sys", max_tokens=32)
    content = payload["messages"][0]["content"]
    assert content[0]["type"] == "image"
    assert content[0]["source"]["data"] == base64.b64encode(b"\x89PNG-one").decode()
    assert content[1]["source"]["media_type"] == "image/jpeg"
    assert content[-1] == {"type": "text", "text": "look"}
    assert payload["system"] == "sys" and payload["max_tokens"] == 32


def test_complete_parses_text():
    client = _client(lambda *a: (200, OK_BODY))
    result = client.complete("hi")
    assert result.text == "OK"
    assert result.model == "gpt-6-luna"
    assert result.usage["input_tokens"] == 3


def test_thinking_blocks_are_ignored_and_text_is_returned():
    body = json.dumps({
        "model": "mimo-v2.6-pro",
        "content": [{"type": "thinking", "thinking": "reasoning..."},
                    {"type": "text", "text": "2"}],
        "usage": {},
    }).encode()
    client = _client(lambda *a: (200, body), role="object_author")
    assert client.complete("how many", max_tokens=256).text == "2"


def test_retry_transient_then_success():
    calls = []

    def transport(url, headers, body, timeout):
        calls.append(url)
        return (429, b'{"error":{"message":"rate limited"}}') if len(calls) == 1 else (200, OK_BODY)

    client = _client(transport, max_retries=2)
    assert client.complete("hi").text == "OK"
    assert len(calls) == 2


def test_retry_exhaustion_raises_api_error():
    calls = []

    def transport(url, headers, body, timeout):
        calls.append(url)
        return 503, b"upstream down"

    client = _client(transport, max_retries=2)
    with pytest.raises(APIError) as info:
        client.complete("hi")
    assert info.value.status == 503
    assert len(calls) == 3  # initial + 2 retries


def test_non_retryable_4xx_does_not_retry():
    calls = []

    def transport(url, headers, body, timeout):
        calls.append(url)
        return 400, b'{"error":{"message":"bad request"}}'

    client = _client(transport, max_retries=2)
    with pytest.raises(APIError) as info:
        client.complete("hi")
    assert info.value.status == 400
    assert len(calls) == 1


def test_transport_error_is_retried():
    calls = []

    def transport(url, headers, body, timeout):
        calls.append(url)
        if len(calls) == 1:
            raise TransportError("network down")
        return 200, OK_BODY

    assert _client(transport, max_retries=2).complete("hi").text == "OK"
    assert len(calls) == 2


def test_malformed_response_is_typed():
    client = _client(lambda *a: (200, b"not json"))
    with pytest.raises(MalformedResponseError):
        client.complete("hi")


def test_error_response_type_is_typed():
    body = json.dumps({"type": "error", "error": {"type": "overloaded_error",
                                                   "message": "overloaded"}}).encode()
    with pytest.raises(APIError) as info:
        _client(lambda *a: (200, body)).complete("hi")
    assert "overloaded" in info.value.message


def test_repr_does_not_leak_token():
    client = _client(lambda *a: (200, OK_BODY))
    text = repr(client)
    assert "test-token-value" not in text
    assert "authorization" not in text.lower() or "Bearer" not in text


def test_headers_avoid_default_urllib_user_agent_and_carry_session():
    captured = {}

    def transport(url, headers, body, timeout):
        captured.update(headers)
        return 200, OK_BODY

    client = _client(transport)
    client.complete("hi")
    assert captured["user-agent"].startswith("p2s-phase3/")
    assert captured["x-opencode-session"]
    assert captured["authorization"] == "Bearer test-token-value"
    assert "test-token-value" not in repr(client)


def test_explicit_session_id_is_used():
    captured = {}

    def transport(url, headers, body, timeout):
        captured.update(headers)
        return 200, OK_BODY

    env = dict(ENV, P2S_LLM_SESSION_ID="run-123")
    _client(transport, environ=env).complete("hi")
    assert captured["x-opencode-session"] == "run-123"
