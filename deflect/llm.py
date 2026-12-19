"""Thin REST clients for Gemini, Claude and OpenAI. No SDKs, just requests.

Every provider gets the same prompt and has to return the same JSON, so evals
compare models apples to apples.
"""
from __future__ import annotations

import json
import os
import re
import time

import requests

DEFAULT_MODELS = {
    "gemini": os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
    "anthropic": os.getenv("ANTHROPIC_MODEL", "claude-haiku-5-5"),
    "openai": os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
    # local, free, no rate limits. Needs Ollama running: https://ollama.com
    "ollama": os.getenv("OLLAMA_MODEL", "qwen2.5:14b"),
}
KEY_ENV = {"gemini": "GEMINI_API_KEY", "anthropic": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY"}
OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434").rstrip("/")


class LLMError(RuntimeError):
    pass


def _post(url: str, headers: dict, body: dict, retries: int = 4, timeout: int = 90) -> dict:
    for attempt in range(retries):
        try:
            resp = requests.post(url, headers=headers, json=body, timeout=timeout)
        except requests.ConnectionError as exc:
            if "11434" in url:
                raise LLMError("can't reach Ollama. Is it running? (open the Ollama app or run `ollama serve`)") from exc
            raise
        if resp.status_code in (429, 500, 502, 503, 529):
            # free tiers rate limit hard, back off and try again
            time.sleep(min(60, 5 * 2 ** attempt))
            continue
        if not resp.ok:
            raise LLMError(f"{resp.status_code}: {resp.text[:300]}")
        return resp.json()
    raise LLMError(f"gave up after {retries} retries (last status {resp.status_code})")


def parse_json(text: str) -> dict:
    text = text.strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fenced:
        text = fenced.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise LLMError(f"model didn't return JSON: {text[:200]}")
    return json.loads(text[start : end + 1])


class LLM:
    def __init__(self, provider: str, model: str | None = None):
        if provider not in DEFAULT_MODELS:
            raise ValueError(f"unknown provider {provider}, pick one of {list(DEFAULT_MODELS)}")
        self.provider = provider
        self.model = model or DEFAULT_MODELS[provider]
        self.key = os.getenv(KEY_ENV[provider]) if provider in KEY_ENV else None
        if provider in KEY_ENV and not self.key:
            raise LLMError(f"set {KEY_ENV[provider]} (see .env.example)")

    def complete_json(self, system: str, user: str) -> dict:
        if self.provider == "ollama":
            data = _post(
                f"{OLLAMA_HOST}/api/chat",
                {"Content-Type": "application/json"},
                {
                    "model": self.model, "stream": False, "format": "json",
                    "options": {"temperature": 0, "num_ctx": 8192},
                    "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                },
                timeout=300,  # first call loads the model into VRAM
            )
            text = data.get("message", {}).get("content", "")
        elif self.provider == "gemini":
            data = _post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent",
                {"x-goog-api-key": self.key, "Content-Type": "application/json"},
                {
                    "systemInstruction": {"parts": [{"text": system}]},
                    "contents": [{"role": "user", "parts": [{"text": user}]}],
                    "generationConfig": {"temperature": 0, "responseMimeType": "application/json"},
                },
            )
            try:
                text = data["candidates"][0]["content"]["parts"][0]["text"]
            except (KeyError, IndexError) as exc:
                raise LLMError(f"unexpected Gemini response: {str(data)[:300]}") from exc
        elif self.provider == "anthropic":
            data = _post(
                "https://api.anthropic.com/v1/messages",
                {"x-api-key": self.key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                {
                    "model": self.model, "max_tokens": 800, "temperature": 0, "system": system,
                    "messages": [{"role": "user", "content": user}],
                },
            )
            text = "".join(b.get("text", "") for b in data.get("content", []))
        else:
            data = _post(
                "https://api.openai.com/v1/chat/completions",
                {"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"},
                {
                    "model": self.model, "temperature": 0,
                    "response_format": {"type": "json_object"},
                    "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                },
            )
            text = data["choices"][0]["message"]["content"]
        return parse_json(text)
