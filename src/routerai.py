"""Minimal client for the RouterAI StreamLake route used by the experiment."""

import json
import time
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

BASE_URL = "https://routerai.ru/api/v1/chat/completions"
MODEL = "deepseek/deepseek-v4-flash"
ROUTE = "streamlake"
PROVIDER = "StreamLake"


@dataclass(frozen=True)
class Completion:
    content: str
    provider: str
    model: str
    finish_reason: str
    seconds: float
    usage: dict


class RouterAI:
    def __init__(self, api_key, effort, timeout):
        self.api_key = api_key
        self.effort = effort
        self.timeout = timeout

    def complete(self, prompt):
        payload = {
            "model": MODEL,
            "messages": [{"role": "user", "content": prompt}],
            "provider": {"order": [ROUTE], "allow_fallbacks": False},
            "reasoning": {"effort": self.effort},
        }
        request = Request(
            BASE_URL, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json", "Accept": "application/json"},
        )
        request.add_unredirected_header("Authorization", f"Bearer {self.api_key}")
        start = time.monotonic()
        try:
            with urlopen(request, timeout=self.timeout) as response:
                body = json.load(response)
        except HTTPError as error:
            error.close()
            raise RuntimeError(f"RouterAI returned HTTP {error.code}") from None
        except (URLError, TimeoutError) as error:
            reason = error.reason if isinstance(error, URLError) else error
            raise RuntimeError(f"RouterAI connection failed ({type(reason).__name__})") from None
        except (json.JSONDecodeError, UnicodeError):
            raise RuntimeError("RouterAI returned a malformed API response") from None

        if not isinstance(body, dict):
            raise RuntimeError("RouterAI response is not an object")
        provider = body.get("provider")
        if not isinstance(provider, str) or provider.casefold() != PROVIDER.casefold():
            raise RuntimeError(f"RouterAI did not confirm the requested {PROVIDER} route")
        choices = body.get("choices")
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            raise RuntimeError("RouterAI returned no completion")
        choice = choices[0]
        message = choice.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        finish_reason = choice.get("finish_reason")
        if finish_reason != "stop":
            raise RuntimeError(f"RouterAI completion did not stop normally ({finish_reason})")
        if not isinstance(content, str) or not content.strip():
            raise RuntimeError("RouterAI returned an empty completion")
        usage = body.get("usage")
        return Completion(
            content, provider, body.get("model") or MODEL, finish_reason,
            round(time.monotonic() - start, 3),
            usage if isinstance(usage, dict) else {},
        )
