from __future__ import annotations

import httpx

from app.engines.base import BrainEngine, BrainResult


class OpenAICompatBrainEngine(BrainEngine):
    name = "openai"

    def __init__(self, base_url: str, api_key: str, default_model: str = "gpt-4o-mini") -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key.strip()
        self.default_model = default_model.strip() or "gpt-4o-mini"

    async def generate(self, prompt: str, model: str = "") -> BrainResult:
        used_model = model.strip() or self.default_model
        if not self.base_url:
            raise RuntimeError("请先在设置中配置 OpenAI 兼容接口地址 (Base URL)。")

        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        payload = {
            "model": used_model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.4,
        }
        url = f"{self.base_url}/chat/completions"
        async with httpx.AsyncClient(timeout=120.0) as client:
            resp = await client.post(url, json=payload, headers=headers)

        if resp.status_code >= 400:
            detail = resp.text[:400]
            raise RuntimeError(f"模型接口请求失败 (HTTP {resp.status_code}): {detail}")

        data = resp.json()
        choices = data.get("choices") or []
        if not choices:
            raise RuntimeError("模型接口未返回 choices 结果。")
        message = choices[0].get("message") or {}
        content = str(message.get("content") or "").strip()
        if not content:
            raise RuntimeError("模型接口返回空内容。")
        return BrainResult(text=content, engine=self.name, model=used_model)
