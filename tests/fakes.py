"""Fake Token Factory transports for tests. No network."""

import io
import json
import urllib.error


def completion(content: str, prompt_tokens: int = 900, completion_tokens: int = 120) -> dict:
    return {
        "id": "chatcmpl-fake",
        "model": "nvidia/Nemotron-3.5-Super-VL",
        "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": content}}],
        "usage": {"prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens,
                  "total_tokens": prompt_tokens + completion_tokens},
    }


class ScriptedTransport:
    """Returns the given replies in order. A reply can be a str (content), a dict (raw JSON) or an int (HTTP error)."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []

    def __call__(self, url, headers, body):
        self.calls.append((url, headers, json.loads(json.dumps(body))))
        r = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(r, int):
            raise urllib.error.HTTPError(url, r, "err", {}, io.BytesIO(b"{}"))
        if isinstance(r, dict):
            return r
        return completion(r)
