"""Клиент ИИ: Claude (Anthropic), OpenAI или Google Gemini через REST.
Если ключ не задан — портал работает в офлайн-режиме (банк заданий + автотесты)."""
import json
import re

import requests

from .prompts import SYSTEM_PROMPT

DEFAULT_MODELS = {
    "anthropic": "claude-sonnet-5-5",
    "openai": "gpt-4o-mini",
    "gemini": "gemini-3.8-flash",
}


class AIClient:
    def __init__(self, provider: str = "", api_key: str = "", model: str = ""):
        self.provider = (provider or "").lower()
        self.api_key = api_key or ""
        self.model = model or DEFAULT_MODELS.get(self.provider, "")

    @property
    def enabled(self) -> bool:
        return bool(self.provider in DEFAULT_MODELS and self.api_key)

    def chat(self, user_prompt: str, max_tokens: int = 2500, json_mode: bool = False) -> str:
        if not self.enabled:
            raise RuntimeError("ИИ не настроен")
        if self.provider == "anthropic":
            r = requests.post("https://api.anthropic.com/v1/messages", timeout=120, headers={
                "x-api-key": self.api_key, "anthropic-version": "2023-06-01",
                "content-type": "application/json"},
                json={"model": self.model, "max_tokens": max_tokens, "system": SYSTEM_PROMPT,
                      "messages": [{"role": "user", "content": user_prompt}]})
            _raise(r)
            return "".join(b.get("text", "") for b in r.json()["content"])
        if self.provider == "openai":
            body = {"model": self.model, "max_completion_tokens": max(max_tokens, 4000),
                    "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                                 {"role": "user", "content": user_prompt}]}
            if json_mode:
                body["response_format"] = {"type": "json_object"}
            r = requests.post("https://api.openai.com/v1/chat/completions", timeout=120,
                              headers={"Authorization": f"Bearer {self.api_key}"}, json=body)
            _raise(r)
            return r.json()["choices"][0]["message"]["content"]
        # gemini
        cfg = {"maxOutputTokens": max(max_tokens * 3, 8192)}  # у моделей 3.x «мышление» тоже тратит токены
        if json_mode:
            cfg["responseMimeType"] = "application/json"
        r = requests.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent",
            params={"key": self.api_key}, timeout=120,
            json={"system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
                  "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                  "generationConfig": cfg})
        _raise(r)
        return "".join(p.get("text", "") for p in r.json()["candidates"][0]["content"]["parts"])

    def test(self):
        """Проверка подключения: (ok, сообщение)."""
        if not self.enabled:
            return False, "ИИ не настроен: добавьте AI_PROVIDER и AI_API_KEY в secrets."
        try:
            ans = self.chat('Ответь одним словом: "работает"', max_tokens=50)
            return True, f"✅ {self.provider} / {self.model}: {ans.strip()[:100]}"
        except Exception as e:  # noqa: BLE001
            return False, f"❌ {self.provider} / {self.model}: {e}"

    def chat_json(self, user_prompt: str, max_tokens: int = 2500) -> dict:
        return extract_json(self.chat(user_prompt, max_tokens, json_mode=True))


def _raise(r):
    if r.status_code >= 400:
        try:
            detail = r.json()
            detail = detail.get("error", detail)
            detail = detail.get("message", detail) if isinstance(detail, dict) else detail
        except ValueError:
            detail = r.text[:300]
        hints = {401: "неверный ключ API", 403: "нет доступа (ключ, регион или права)",
                 404: "модель не найдена — проверьте AI_MODEL", 429: "превышен лимит запросов или нет средств на счёте"}
        raise RuntimeError(f"HTTP {r.status_code}: {hints.get(r.status_code, 'ошибка сервиса ИИ')}. {detail}")


def extract_json(text: str) -> dict:
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("ИИ вернул не JSON")
    return json.loads(text[start:end + 1])
