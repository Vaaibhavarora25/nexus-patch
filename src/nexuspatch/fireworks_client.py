import asyncio
import json
import os
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable

DEFAULT_FIREWORKS_URL = "https://api.fireworks.ai/inference/v1/chat/completions"
DEFAULT_FIREWORKS_MODEL = "accounts/fireworks/models/deepseek-v3p1"

TransportFn = Callable[[urllib.request.Request, float], tuple[int, dict[str, str], bytes]]


@dataclass
class CompletionResponse:
    content: str
    tokens_generated: int
    latency_ms: float
    model: str
    used_live_api: bool


def _default_transport(
    req: urllib.request.Request,
    timeout_sec: float,
) -> tuple[int, dict[str, str], bytes]:
    with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
        status = getattr(resp, "status", 200)
        headers = {k: v for k, v in resp.headers.items()}
        body = resp.read()
        return status, headers, body


class FireworksClient:
    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        base_url: str = DEFAULT_FIREWORKS_URL,
        timeout_sec: float = 30.0,
        simulated_step_ms: float = 20.0,
        transport: TransportFn | None = None,
        force_offline: bool = False,
    ) -> None:
        resolved_key = api_key
        if resolved_key is None:
            resolved_key = os.getenv("FIREWORKS_API_KEY") or os.getenv("SUBQ_API_KEY") or ""
        self.api_key = resolved_key.strip()
        self.model = (model or os.getenv("FIREWORKS_MODEL") or DEFAULT_FIREWORKS_MODEL).strip()
        self.base_url = base_url
        self.timeout_sec = timeout_sec
        self.simulated_step_ms = max(1.0, float(simulated_step_ms))
        self._transport = transport or _default_transport
        self.force_offline = force_offline

    @property
    def has_live_key(self) -> bool:
        return bool(self.api_key) and not self.force_offline

    def build_request(
        self,
        messages: list[dict[str, str]],
        temperature: float = 0.0,
        max_tokens: int = 512,
    ) -> urllib.request.Request:
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        data = json.dumps(payload).encode("utf-8")
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        return urllib.request.Request(
            url=self.base_url,
            data=data,
            headers=headers,
            method="POST",
        )

    def complete_sync(
        self,
        messages: list[dict[str, str]],
        fallback_content: str,
        temperature: float = 0.0,
        max_tokens: int = 512,
        step_multiplier: float = 1.0,
    ) -> CompletionResponse:
        start = time.perf_counter()
        if self.has_live_key:
            req = self.build_request(
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
            )
            try:
                status, _headers, raw_body = self._transport(req, self.timeout_sec)
                if 200 <= status < 300:
                    parsed: dict[str, Any] = json.loads(raw_body.decode("utf-8"))
                    choices = parsed.get("choices") or []
                    content = ""
                    if choices and isinstance(choices[0], dict):
                        msg = choices[0].get("message") or {}
                        content = str(msg.get("content") or "").strip()
                    usage = parsed.get("usage") or {}
                    tokens = int(usage.get("completion_tokens") or max(16, len(content.split()) * 2))
                    elapsed_ms = (time.perf_counter() - start) * 1000.0
                    if content:
                        return CompletionResponse(
                            content=content,
                            tokens_generated=tokens,
                            latency_ms=elapsed_ms,
                            model=self.model,
                            used_live_api=True,
                        )
            except (urllib.error.URLError, TimeoutError, ValueError, KeyError):
                pass

        delay_sec = (self.simulated_step_ms * step_multiplier) / 1000.0
        time.sleep(delay_sec)
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        tokens = max(24, int(len(fallback_content.split()) * 1.4))
        return CompletionResponse(
            content=fallback_content,
            tokens_generated=tokens,
            latency_ms=elapsed_ms,
            model=self.model,
            used_live_api=False,
        )

    async def complete_async(
        self,
        messages: list[dict[str, str]],
        fallback_content: str,
        temperature: float = 0.0,
        max_tokens: int = 512,
        step_multiplier: float = 1.0,
    ) -> CompletionResponse:
        if self.has_live_key:
            return await asyncio.to_thread(
                self.complete_sync,
                messages,
                fallback_content,
                temperature,
                max_tokens,
                step_multiplier,
            )

        start = time.perf_counter()
        delay_sec = (self.simulated_step_ms * step_multiplier) / 1000.0
        if sys.platform == "win32":
            await asyncio.to_thread(time.sleep, delay_sec)
        else:
            await asyncio.sleep(delay_sec)
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        tokens = max(24, int(len(fallback_content.split()) * 1.4))
        return CompletionResponse(
            content=fallback_content,
            tokens_generated=tokens,
            latency_ms=elapsed_ms,
            model=self.model,
            used_live_api=False,
        )
