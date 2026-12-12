"""Anthropic Messages API client for the Phase 3 agents.

The endpoint and token are read from the shell environment only:

    ANTHROPIC_BASE_URL    e.g. https://api.anthropic.com or a compatible proxy
    ANTHROPIC_AUTH_TOKEN  bearer token (preferred; same variable Claude Code uses)
    ANTHROPIC_API_KEY     alternative x-api-key credential

Values are never printed, logged, written to disk or defaulted.  If no
credential is configured the client raises ``MissingCredentialsError`` instead
of silently running.

Both Phase 3 roles accept multi-image input; images are passed as Anthropic
base64 content blocks.  See ``configs/agents.yaml`` for the role -> model map
and the retry policy.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Sequence

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_CONFIG = REPO_ROOT / "configs" / "agents.yaml"

# A transport returns (http_status, raw_body_bytes).  It must not raise for an
# HTTP error status; only for a transport-level failure (which it may surface as
# LLMError, or let urllib raise URLError, which the client maps).
Transport = Callable[[str, dict[str, str], bytes, float], tuple[int, bytes]]


# --------------------------------------------------------------------------
# errors
# --------------------------------------------------------------------------

class LLMError(Exception):
    """Typed failure.  ``kind`` is stable and machine-readable."""

    kind = "llm_error"
    retryable = False

    def __init__(self, message: str, *, status: int | None = None,
                 retryable: bool | None = None, detail: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.status = status
        if retryable is not None:
            self.retryable = retryable
        self.detail = detail

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"kind": self.kind, "message": self.message}
        if self.status is not None:
            out["status"] = self.status
        if self.detail:
            out["detail"] = self.detail
        return out


class MissingCredentialsError(LLMError):
    kind = "missing_credentials"


class ConfigError(LLMError):
    kind = "config_error"


class APIError(LLMError):
    kind = "api_error"


class TransportError(LLMError):
    kind = "transport_error"
    retryable = True


class MalformedResponseError(LLMError):
    kind = "malformed_response"


# --------------------------------------------------------------------------
# images and results
# --------------------------------------------------------------------------

_MEDIA_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
}


@dataclass(frozen=True)
class ImageInput:
    """One image to send as a base64 content block."""

    data: bytes
    media_type: str = "image/png"

    @classmethod
    def from_path(cls, path: str | Path) -> "ImageInput":
        p = Path(path)
        media_type = _MEDIA_TYPES.get(p.suffix.lower())
        if media_type is None:
            raise ConfigError(f"unsupported image extension: {p.suffix!r}")
        return cls(p.read_bytes(), media_type)

    @classmethod
    def from_bytes(cls, data: bytes, media_type: str = "image/png") -> "ImageInput":
        return cls(data, media_type)

    def to_block(self) -> dict[str, Any]:
        return {
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": self.media_type,
                "data": base64.b64encode(self.data).decode("ascii"),
            },
        }


@dataclass
class LLMResult:
    text: str
    model: str
    raw: dict[str, Any]
    usage: dict[str, Any]


@dataclass
class ToolUse:
    id: str
    name: str
    input: dict[str, Any]


@dataclass
class TurnResult:
    """One assistant turn: final text plus any tool_use requests."""

    text: str
    tool_uses: list[ToolUse]
    content: list[dict[str, Any]]
    raw: dict[str, Any]
    usage: dict[str, Any]
    stop_reason: str | None


_TOOL_CALL_RE = re.compile(
    r"<tool_call>\s*<function=([A-Za-z0-9_]+)>(.*?)(?:</function>|</tool_call>|$)",
    re.S)
_PARAM_SPLIT_RE = re.compile(r"<parameter=([A-Za-z0-9_]+)>")
_FUNCTION_RE = re.compile(r"<function=([A-Za-z0-9_]+)>(.*)", re.S)


def _decode_param(value: str) -> Any:
    value = value.replace("</parameter>", "").replace("</tool_call>", "")
    value = value.replace("</function>", "").strip()
    try:
        return json.loads(value)
    except (ValueError, TypeError):
        return value


def parse_text_tool_calls(text: str) -> list[ToolUse]:
    """Parse XML-ish tool calls that some providers emit as plain text.

    Observed format::

        <tool_call><function=write_program>
        <parameter=object>demo</parameter>
        <parameter=source>from p2s.dsl import Program ...</parameter>
        </function></tool_call>

    Also accepts a fenced JSON object with name/tool and arguments/parameters.
    Returns an empty list when nothing matches.
    """
    uses: list[ToolUse] = []
    stripped = text.strip()
    matches = list(_TOOL_CALL_RE.finditer(stripped))
    if not matches:
        bare = _FUNCTION_RE.search(stripped)
        if bare:
            matches = [bare]
    for match in matches:
        name = match.group(1)
        body = match.group(2)
        parts = _PARAM_SPLIT_RE.split(body)
        args: dict[str, Any] = {}
        # split() gives [preamble, key1, value1, key2, value2, ...]
        for index in range(1, len(parts) - 1, 2):
            args[parts[index]] = _decode_param(parts[index + 1])
        uses.append(ToolUse(id=f"text-{len(uses)}", name=name, input=args))
    if uses:
        return uses
    for match in re.finditer(r"```(?:json)?\s*(\{.*?\})\s*```", stripped, re.S):
        try:
            data = json.loads(match.group(1))
        except ValueError:
            continue
        if not isinstance(data, dict):
            continue
        name = data.get("name") or data.get("tool")
        if not name:
            continue
        args = data.get("arguments") or data.get("parameters") or data.get("input") or {}
        uses.append(ToolUse(id=f"text-{len(uses)}", name=str(name),
                            input=dict(args) if isinstance(args, dict) else {}))
    return uses


# --------------------------------------------------------------------------
# default transport (stdlib only; no token in errors)
# --------------------------------------------------------------------------

def _urllib_transport(url: str, headers: dict[str, str], body: bytes,
                      timeout: float) -> tuple[int, bytes]:
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return int(response.status), response.read()
    except urllib.error.HTTPError as exc:  # status carried in the body
        return int(exc.code), exc.read()
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise TransportError(f"request failed: {exc}") from exc


# --------------------------------------------------------------------------
# client
# --------------------------------------------------------------------------

def load_agent_config(path: str | Path | None = None) -> dict[str, Any]:
    import yaml  # imported lazily so host-side tooling can run without it

    p = Path(path) if path else DEFAULT_CONFIG
    try:
        data = yaml.safe_load(p.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ConfigError(f"cannot read agent config {p}: {exc}") from exc
    except yaml.YAMLError as exc:
        raise ConfigError(f"invalid YAML in {p}: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("agents"), dict):
        raise ConfigError(f"{p} has no 'agents' mapping")
    return data


class LLMClient:
    """Minimal Anthropic Messages API client with typed failures and retries."""

    def __init__(
        self,
        *,
        role: str | None = None,
        model: str | None = None,
        config_path: str | Path | None = None,
        transport: Transport | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
        backoff_s: float | None = None,
        environ: dict[str, str] | None = None,
    ) -> None:
        self.config = load_agent_config(config_path)
        agents = self.config["agents"]
        if model is None:
            if role is None:
                raise ConfigError("either role or model is required")
            if role not in agents:
                raise ConfigError(f"unknown agent role {role!r}; known: {sorted(agents)}")
            model = str(agents[role].get("model") or "").strip()
            if not model:
                raise ConfigError(f"agent role {role!r} has no model")
        self.role = role
        self.model = model

        api = self.config.get("api") or {}
        env = environ if environ is not None else dict(os.environ)
        base_url = str(env.get(api.get("base_url_env", "ANTHROPIC_BASE_URL")) or "").strip()
        token = str(env.get(api.get("auth_token_env", "ANTHROPIC_AUTH_TOKEN")) or "").strip()
        api_key = str(env.get("ANTHROPIC_API_KEY") or "").strip()
        if not base_url:
            raise MissingCredentialsError(
                f"{api.get('base_url_env', 'ANTHROPIC_BASE_URL')} is not set; "
                "configure the endpoint in the shell environment")
        if not token and not api_key:
            raise MissingCredentialsError(
                f"{api.get('auth_token_env', 'ANTHROPIC_AUTH_TOKEN')} is not set; "
                "configure the credential in the shell environment")
        self._endpoint = _messages_endpoint(base_url)
        self._headers = {
            "content-type": "application/json",
            "anthropic-version": str(api.get("api_version", "2023-06-01")),
            # A recognizable non-urllib agent: the proxy's Cloudflare layer
            # rejects the default Python-urllib signature with a 403 (1010).
            "user-agent": str(api.get("user_agent", "p2s-phase3/0.1")),
        }
        # The development proxy routes requests by session; a stable per-client
        # id lets it route/cache efficiently.  Value is not a credential.
        session_header = str(api.get("session_header") or "").strip()
        if session_header:
            session_id = str(env.get(api.get("session_id_env", "P2S_LLM_SESSION_ID")) or "").strip()
            if not session_id:
                import uuid

                session_id = str(uuid.uuid4())
            self._headers[session_header.lower()] = session_id
        # Mirror Claude Code: ANTHROPIC_AUTH_TOKEN is sent as a bearer token.
        if token:
            self._headers["authorization"] = f"Bearer {token}"
        if api_key:
            self._headers["x-api-key"] = api_key

        self._transport: Transport = transport or _urllib_transport
        self._timeout = float(timeout if timeout is not None else api.get("request_timeout_s", 120))
        self._max_retries = int(max_retries if max_retries is not None else api.get("max_retries", 2))
        self._backoff_s = float(backoff_s if backoff_s is not None else api.get("retry_backoff_s", 2.0))
        # Never expose credentials through repr().
        self._headers_repr = sorted(self._headers)

    # -- request ----------------------------------------------------------

    def build_payload(
        self,
        prompt: str,
        *,
        images: Sequence[ImageInput | str | Path] = (),
        system: str | None = None,
        max_tokens: int = 1024,
        temperature: float | None = None,
    ) -> dict[str, Any]:
        content: list[dict[str, Any]] = []
        for item in images:
            image = item if isinstance(item, ImageInput) else ImageInput.from_path(item)
            content.append(image.to_block())
        content.append({"type": "text", "text": prompt})
        payload: dict[str, Any] = {
            "model": self.model,
            "max_tokens": int(max_tokens),
            "messages": [{"role": "user", "content": content}],
        }
        if system:
            payload["system"] = system
        if temperature is not None:
            payload["temperature"] = float(temperature)
        return payload

    def complete(
        self,
        prompt: str,
        *,
        images: Sequence[ImageInput | str | Path] = (),
        system: str | None = None,
        max_tokens: int = 1024,
        temperature: float | None = None,
    ) -> LLMResult:
        payload = self.build_payload(prompt, images=images, system=system,
                                     max_tokens=max_tokens, temperature=temperature)
        data = self._post(payload)
        return self._result_from_data(data)

    def run_turn(
        self,
        messages: Sequence[dict[str, Any]],
        *,
        tools: Sequence[dict[str, Any]] | None = None,
        system: str | None = None,
        max_tokens: int = 4096,
        temperature: float | None = None,
    ) -> TurnResult:
        """One multi-turn Messages call, returning tool_use requests.

        The caller appends ``result.content`` as the assistant message, then a
        user message with ``tool_result`` blocks for each requested tool.
        """
        payload: dict[str, Any] = {
            "model": self.model,
            "max_tokens": int(max_tokens),
            "messages": list(messages),
        }
        if tools:
            payload["tools"] = list(tools)
        if system:
            payload["system"] = system
        if temperature is not None:
            payload["temperature"] = float(temperature)
        data = self._post(payload)
        content = data.get("content") or []
        if not isinstance(content, list):
            raise MalformedResponseError("response content is not a list")
        text = "".join(str(block.get("text") or "") for block in content
                       if isinstance(block, dict) and block.get("type") == "text")
        tool_uses = [ToolUse(id=str(block.get("id")), name=str(block.get("name")),
                             input=dict(block.get("input") or {}))
                     for block in content
                     if isinstance(block, dict) and block.get("type") == "tool_use"]
        return TurnResult(text=text, tool_uses=tool_uses, content=content,
                          raw=data, usage=dict(data.get("usage") or {}),
                          stop_reason=data.get("stop_reason"))

    def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        attempts = self._max_retries + 1
        last_error: LLMError | None = None
        for attempt in range(1, attempts + 1):
            try:
                status, raw = self._transport(self._endpoint, dict(self._headers), body, self._timeout)
            except LLMError as exc:
                last_error = exc
                if exc.retryable and attempt < attempts:
                    self._sleep_backoff(attempt)
                    continue
                raise
            if 200 <= status < 300:
                return self._decode_response(raw)
            detail = _safe_body(raw)
            retryable = status in (408, 409, 425, 429) or status >= 500
            last_error = APIError(
                f"HTTP {status} from messages endpoint", status=status,
                retryable=retryable, detail=detail)
            if retryable and attempt < attempts:
                self._sleep_backoff(attempt)
                continue
            raise last_error
        raise last_error or APIError("request failed without a response")

    def _sleep_backoff(self, attempt: int) -> None:
        time.sleep(self._backoff_s * (2 ** (attempt - 1)))

    def _decode_response(self, raw: bytes) -> dict[str, Any]:
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise MalformedResponseError(
                "messages endpoint returned non-JSON", detail=_safe_body(raw)) from exc
        if not isinstance(data, dict):
            raise MalformedResponseError("messages endpoint returned a non-object JSON value")
        if data.get("type") == "error" or "error" in data:
            err = data.get("error") or {}
            raise APIError(str(err.get("message") or "API error"),
                           detail=str(err.get("type") or "")[:200])
        if not isinstance(data.get("content"), list):
            raise MalformedResponseError("response has no content list",
                                         detail=_safe_body(raw))
        return data

    def _result_from_data(self, data: dict[str, Any]) -> LLMResult:
        text = "".join(str(block.get("text") or "") for block in data.get("content") or []
                       if isinstance(block, dict) and block.get("type") == "text")
        return LLMResult(text=text, model=str(data.get("model") or self.model),
                         raw=data, usage=dict(data.get("usage") or {}))

    def __repr__(self) -> str:  # never include header values
        return f"LLMClient(role={self.role!r}, model={self.model!r}, headers={self._headers_repr})"


def _messages_endpoint(base_url: str) -> str:
    base = base_url.rstrip("/")
    if base.endswith("/messages"):
        return base
    if base.endswith("/v1"):
        return base + "/messages"
    return base + "/v1/messages"


def _safe_body(raw: bytes, limit: int = 500) -> str:
    """Decode an error body for a typed error, without any credential."""
    try:
        text = raw.decode("utf-8", "replace")
    except Exception:  # pragma: no cover - decode with replace cannot fail
        text = "<undecodable>"
    return text[:limit]


# --------------------------------------------------------------------------
# smoke entry point
# --------------------------------------------------------------------------

def _tiny_png(color: tuple[int, int, int], size: int = 48) -> bytes:
    """Solid PNG, generated in memory (Pillow is a Phase 1 dependency)."""
    from io import BytesIO

    from PIL import Image

    buf = BytesIO()
    Image.new("RGB", (size, size), color).save(buf, format="PNG")
    return buf.getvalue()


def _smoke_one(role: str, *, config_path: str | Path | None) -> bool:
    try:
        client = LLMClient(role=role, config_path=config_path)
    except LLMError as exc:
        print(f"SMOKE {role} FAIL {exc.kind}: {exc.message}", file=sys.stderr)
        return False

    img_a = ImageInput.from_bytes(_tiny_png((220, 30, 30)))
    img_b = ImageInput.from_bytes(_tiny_png((30, 60, 220)))
    ok = True
    try:
        single = client.complete("Reply with the single word OK.", images=[img_a],
                                 max_tokens=128)
    except LLMError as exc:
        print(f"SMOKE {role} FAIL single {exc.kind}: {exc.message}", file=sys.stderr)
        return False
    print(f"SMOKE {role} single model={single.model} text={single.text.strip()[:40]!r}")
    ok = ok and bool(single.text.strip())

    try:
        multi = client.complete(
            "How many images did you receive? Reply with the number only.",
            images=[img_a, img_b], max_tokens=128)
    except LLMError as exc:
        print(f"SMOKE {role} FAIL multi {exc.kind}: {exc.message}", file=sys.stderr)
        return False
    print(f"SMOKE {role} multi model={multi.model} text={multi.text.strip()[:40]!r}")
    ok = ok and bool(multi.text.strip())
    return ok


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Anthropic Messages API client (Phase 3)")
    parser.add_argument("--smoke", action="store_true",
                        help="send a minimal single-image and multi-image request per role")
    parser.add_argument("--role", default=None, help="only smoke this role")
    parser.add_argument("--model", default=None, help="smoke this model with an ad-hoc role")
    parser.add_argument("--config", default=None, help="agents.yaml path")
    parser.add_argument("--prompt", default=None, help="one-shot prompt (requires --role/--model)")
    parser.add_argument("--image", action="append", default=[], help="image path (repeatable)")
    parser.add_argument("--max-tokens", type=int, default=256)
    args = parser.parse_args(argv)

    if args.prompt:
        try:
            client = LLMClient(role=args.role, model=args.model, config_path=args.config)
            result = client.complete(args.prompt, images=args.image, max_tokens=args.max_tokens)
        except LLMError as exc:
            print(f"LLM_ERROR {exc.kind}: {exc.message}", file=sys.stderr)
            return 2
        print(result.text)
        return 0

    if not args.smoke:
        parser.error("nothing to do: pass --smoke or --prompt")
    if args.role or args.model:
        roles = [args.role] if args.role else []
        if args.model:
            try:
                client = LLMClient(model=args.model, config_path=args.config)
                result = client.complete("Reply with the single word OK.", max_tokens=128)
            except LLMError as exc:
                print(f"SMOKE model={args.model} FAIL {exc.kind}: {exc.message}", file=sys.stderr)
                return 2
            print(f"SMOKE model={result.model} text={result.text.strip()[:40]!r}")
            return 0 if result.text.strip() else 1
    else:
        roles = ["scene_coordinator", "object_author"]
    results = [_smoke_one(role, config_path=args.config) for role in roles]
    return 0 if all(results) else 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
