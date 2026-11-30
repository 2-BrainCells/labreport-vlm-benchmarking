"""DeepInfra chat client (OpenAI-compatible) with an on-disk response cache.

Every model call in the project goes through `DeepInfraClient.chat`, so re-running
an evaluation never pays for the same call twice.
"""

from __future__ import annotations

import base64
import hashlib
import json
import mimetypes
import os
import time
from pathlib import Path
from typing import Any

import diskcache
from dotenv import load_dotenv
from openai import APIConnectionError, APITimeoutError, InternalServerError, OpenAI, RateLimitError
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from labbench.config import DATA_DIR, load_models_config

RETRYABLE = (APIConnectionError, APITimeoutError, RateLimitError, InternalServerError)


def image_to_data_url(path: str | Path) -> str:
    """Encode a local image as a base64 data URL for the OpenAI vision message format."""
    path = Path(path)
    mime = mimetypes.guess_type(path.name)[0] or "image/png"
    data = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{data}"


def request_hash(model: str, messages: list[dict[str, Any]], params: dict[str, Any]) -> str:
    payload = json.dumps(
        {"model": model, "messages": messages, "params": params}, sort_keys=True, default=str
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class DeepInfraClient:
    def __init__(self, cfg: dict[str, Any] | None = None, cache_dir: Path | None = None):
        cfg = cfg or load_models_config()
        load_dotenv()
        key = os.environ.get(cfg["provider"]["api_key_env"])
        if not key:
            raise RuntimeError(f"Set {cfg['provider']['api_key_env']} in .env (see .env.example).")
        gen = cfg.get("generation", {})
        self.params = {
            "temperature": gen.get("temperature", 0),
            "max_tokens": gen.get("max_tokens", 1024),
        }
        self.max_retries = int(gen.get("max_retries", 2))
        self.client = OpenAI(
            api_key=key,
            base_url=cfg["provider"]["base_url"],
            timeout=gen.get("timeout_s", 120),
            max_retries=0,  # retries handled by tenacity below
        )
        self.prices = {
            m["id"]: (m.get("price_in_per_m"), m.get("price_out_per_m"))
            for m in cfg.get("models", [])
        }
        self.cache = diskcache.Cache(str(cache_dir or DATA_DIR / ".cache" / "llm"))

    def _cost(self, model: str, tin: int | None, tout: int | None) -> float | None:
        pin, pout = self.prices.get(model, (None, None))
        if pin is None or pout is None or tin is None or tout is None:
            return None
        return (tin * pin + tout * pout) / 1_000_000

    def chat(self, model: str, messages: list[dict[str, Any]]) -> dict[str, Any]:
        """Return {text, input_tokens, output_tokens, latency_s, cost_usd, cached, hash}."""
        key = request_hash(model, messages, self.params)
        if key in self.cache:
            out = dict(self.cache[key])
            out["cached"] = True
            return out

        @retry(
            retry=retry_if_exception_type(RETRYABLE),
            stop=stop_after_attempt(self.max_retries + 1),
            wait=wait_exponential(multiplier=2, min=2, max=30),
            reraise=True,
        )
        def _call():
            return self.client.chat.completions.create(
                model=model, messages=messages, **self.params
            )

        t0 = time.monotonic()
        resp = _call()
        latency = time.monotonic() - t0
        usage = getattr(resp, "usage", None)
        tin = getattr(usage, "prompt_tokens", None)
        tout = getattr(usage, "completion_tokens", None)
        out = {
            "text": resp.choices[0].message.content or "",
            "input_tokens": tin,
            "output_tokens": tout,
            "latency_s": round(latency, 3),
            "cost_usd": self._cost(model, tin, tout),
            "cached": False,
            "hash": key,
        }
        self.cache[key] = out
        return out
