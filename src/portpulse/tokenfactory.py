"""Nebius Token Factory client (OpenAI-compatible chat completions).

Plain urllib, like news.py, so there is no extra SDK to install. The transport
is swappable so tests never touch the network.

Every call is appended to a JSONL log (.cache/tokenfactory_calls.jsonl):
time, purpose, model, status, latency and token counts. This is the proof of
runtime Token Factory use for the hackathon judges. The API key and the
message text are never written to the log.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

from .news import urllib_transport

BASE_URL = "https://api.tokenfactory.nebius.com/v1/"
DEFAULT_MODEL = "nvidia/Nemotron-3.5-Super-VL"
DEFAULT_LOG = Path(".cache/tokenfactory_calls.jsonl")

# Model page price (read Dec 20, 2026), USD per 1M tokens. Used only for the
# cost estimate in `portpulse calls`.
PRICE_IN_PER_M = 0.30
PRICE_OUT_PER_M = 0.90

# transport(url, headers, body) -> parsed JSON
Transport = Callable[[str, dict[str, str], dict], dict]

# How to ask for JSON. Token Factory docs show more than one shape, so this is
# a setting. "schema" = OpenAI style {name, schema, strict}; "schema_raw" =
# raw JSON Schema as json_schema; "json_object" = any JSON; "none" = prompt only.
RESPONSE_FORMATS = ("schema", "schema_raw", "json_object", "none")


class TokenFactoryError(RuntimeError):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class CallLog:
    def __init__(self, path: str | Path | None = DEFAULT_LOG):
        self.path = Path(path) if path else None

    def write(self, record: dict) -> None:
        if not self.path:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, sort_keys=True) + "\n")

    def read(self) -> list[dict]:
        if not self.path or not self.path.exists():
            return []
        return [json.loads(line) for line in self.path.read_text(encoding="utf-8").splitlines() if line.strip()]


def summarize_log(records: list[dict]) -> dict:
    ok = [r for r in records if r.get("status") == "ok"]
    tin = sum(r.get("prompt_tokens") or 0 for r in ok)
    tout = sum(r.get("completion_tokens") or 0 for r in ok)
    return {
        "calls": len(records),
        "ok": len(ok),
        "failed": len(records) - len(ok),
        "prompt_tokens": tin,
        "completion_tokens": tout,
        "est_cost_usd": round(tin / 1e6 * PRICE_IN_PER_M + tout / 1e6 * PRICE_OUT_PER_M, 6),
        "models": sorted({r.get("model", "") for r in records}),
        "first": min((r["ts"] for r in records), default=None),
        "last": max((r["ts"] for r in records), default=None),
    }


class TokenFactory:
    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        base_url: str | None = None,
        transport: Transport = urllib_transport,
        log: CallLog | None = None,
        response_format: str = "schema",
        max_http_retries: int = 2,
        sleep: Callable[[float], None] = time.sleep,
        thinking: bool | None = None,
    ):
        self.api_key = api_key if api_key is not None else os.environ.get("NEBIUS_API_KEY", "")
        self.model = model or os.environ.get("PORTPULSE_MODEL") or DEFAULT_MODEL
        self.base_url = (base_url or os.environ.get("NEBIUS_BASE_URL") or BASE_URL).rstrip("/") + "/"
        self.transport = transport
        self.log = log if log is not None else CallLog()
        if response_format not in RESPONSE_FORMATS:
            raise ValueError(f"response_format must be one of {RESPONSE_FORMATS}")
        self.response_format = response_format
        self.max_http_retries = max_http_retries
        self.sleep = sleep
        # Nemotron thinks out loud by default; the reasoning eats max_tokens and cuts the JSON off.
        self.thinking = thinking if thinking is not None else os.environ.get("PORTPULSE_THINKING", "") == "1"
        self.calls = 0  # live calls attempted

    @property
    def url(self) -> str:
        return self.base_url + "chat/completions"

    def _format(self, schema: dict | None, name: str) -> dict | None:
        if schema is None or self.response_format == "none":
            return None
        if self.response_format == "json_object":
            return {"type": "json_object"}
        if self.response_format == "schema_raw":
            return {"type": "json_schema", "json_schema": schema}
        return {"type": "json_schema", "json_schema": {"name": name, "schema": schema, "strict": True}}

    def request_body(self, messages: list[dict], schema: dict | None = None, name: str = "output",
                     temperature: float = 0.0, max_tokens: int = 1500) -> dict:
        body = {"model": self.model, "messages": messages, "temperature": temperature, "max_tokens": max_tokens}
        if not self.thinking:
            body["chat_template_kwargs"] = {"enable_thinking": False}
        fmt = self._format(schema, name)
        if fmt:
            body["response_format"] = fmt
        return body

    def chat(self, messages: list[dict], schema: dict | None = None, name: str = "output",
             purpose: str = "chat", meta: dict | None = None, **kw) -> str:
        """Send one chat completion; return the assistant text. Logs every attempt."""
        if not self.api_key:
            raise TokenFactoryError("NEBIUS_API_KEY is not set (add it to .env)")
        body = self.request_body(messages, schema, name, **kw)
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        attempt = 0
        while True:
            attempt += 1
            self.calls += 1
            t0 = time.monotonic()
            rec = {
                "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "purpose": purpose,
                "model": self.model,
                "endpoint": self.url,
                "http_attempt": attempt,
                "response_format": body.get("response_format", {}).get("type", "none"),
                "has_image": _has_image(messages),
                **(meta or {}),
            }
            try:
                data = self.transport(self.url, headers, body)
            except urllib.error.HTTPError as e:
                rec.update(status="http_error", http_status=e.code, latency_ms=_ms(t0))
                self.log.write(rec)
                # Retry rate limits and server errors with a short backoff.
                if (e.code == 429 or e.code >= 500) and attempt <= self.max_http_retries:
                    self.sleep(2 ** attempt)
                    continue
                # Some deployments may reject a response_format shape: fall back once to json_object.
                if e.code in (400, 422) and body.get("response_format", {}).get("type") == "json_schema":
                    body["response_format"] = {"type": "json_object"}
                    continue
                # A deployment may reject chat_template_kwargs: drop it once and retry.
                if e.code in (400, 422) and "chat_template_kwargs" in body:
                    body.pop("chat_template_kwargs")
                    continue
                raise TokenFactoryError(f"Token Factory returned HTTP {e.code}", status=e.code) from e
            except urllib.error.URLError as e:
                rec.update(status="network_error", error=str(e.reason)[:200], latency_ms=_ms(t0))
                self.log.write(rec)
                raise TokenFactoryError(f"Token Factory unreachable: {e.reason}") from e

            usage = data.get("usage") or {}
            choice = (data.get("choices") or [{}])[0]
            msg = choice.get("message") or {}
            rec.update(
                status="ok",
                latency_ms=_ms(t0),
                response_id=data.get("id"),
                response_model=data.get("model"),
                finish_reason=choice.get("finish_reason"),
                prompt_tokens=usage.get("prompt_tokens"),
                completion_tokens=usage.get("completion_tokens"),
                total_tokens=usage.get("total_tokens"),
                reasoning_tokens=(usage.get("completion_tokens_details") or {}).get("reasoning_tokens"),
            )
            if msg.get("refusal"):
                rec["status"] = "refusal"
                self.log.write(rec)
                raise TokenFactoryError(f"model refused: {str(msg['refusal'])[:200]}")
            self.log.write(rec)
            return _text(msg.get("content"))


def _ms(t0: float) -> int:
    return int((time.monotonic() - t0) * 1000)


def _text(content) -> str:
    if isinstance(content, list):  # some servers return content parts
        return "".join(p.get("text", "") for p in content if isinstance(p, dict))
    return content or ""


def _has_image(messages: list[dict]) -> bool:
    for m in messages:
        c = m.get("content")
        if isinstance(c, list) and any(isinstance(p, dict) and p.get("type") == "image_url" for p in c):
            return True
    return False
