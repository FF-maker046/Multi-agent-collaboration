"""DeepSeek Harness 适配器。

基于 DeepSeek OpenAI 兼容接口实现 1v1 工程对话及带工作区上下文扫描的协作执行器。
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import httpx

from app.engines.base import AgentRunner, BrainEngine, BrainResult, RunnerEvent


def _scan_workspace_summary(workdir: Path, max_files: int = 40) -> str:
    """采集目标目录的精简文件树摘要供 DeepSeek Harness 分析。"""
    if not workdir.exists():
        return "（目录不存在）"
    ignored = {".git", ".venv", "node_modules", "__pycache__", "dist", ".pytest_cache"}
    items: list[str] = []
    for path in sorted(workdir.rglob("*")):
        if any(part in ignored for part in path.parts):
            continue
        if path.is_file():
            try:
                rel = path.relative_to(workdir).as_posix()
            except ValueError:
                rel = path.name
            items.append(rel)
            if len(items) >= max_files:
                items.append("...（已截断）")
                break
    return "\n".join(items) if items else "（空目录）"


class DeepSeekBrainEngine(BrainEngine):
    name = "deepseek"

    def __init__(
        self,
        base_url: str = "https://api.deepseek.com/v1",
        api_key: str = "",
        default_model: str = "deepseek-chat",
    ) -> None:
        self.base_url = (base_url or "https://api.deepseek.com/v1").rstrip("/")
        self.api_key = api_key.strip()
        self.default_model = (default_model or "deepseek-chat").strip()

    async def generate(self, prompt: str, model: str = "") -> BrainResult:
        if not self.api_key:
            raise RuntimeError(
                "尚未配置 DeepSeek Harness API Key。请在「设置 → DeepSeek Harness」中填写 API Key 后重试。"
            )
        used_model = model.strip() or self.default_model
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}",
        }
        payload = {
            "model": used_model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.3,
        }
        url = f"{self.base_url}/chat/completions"
        async with httpx.AsyncClient(timeout=120.0) as client:
            resp = await client.post(url, json=payload, headers=headers)

        if resp.status_code >= 400:
            detail = resp.text[:400]
            raise RuntimeError(f"DeepSeek 接口请求失败 (HTTP {resp.status_code}): {detail}")

        data = resp.json()
        choices = data.get("choices") or []
        if not choices:
            raise RuntimeError("DeepSeek 接口未返回有效 choices。")
        content = str((choices[0].get("message") or {}).get("content") or "").strip()
        if not content:
            raise RuntimeError("DeepSeek 接口返回空内容。")
        return BrainResult(text=content, engine=self.name, model=used_model)


class DeepSeekHarnessRunner(AgentRunner):
    name = "deepseek"

    def __init__(
        self,
        base_url: str = "https://api.deepseek.com/v1",
        api_key: str = "",
        default_model: str = "deepseek-chat",
    ) -> None:
        self._engine = DeepSeekBrainEngine(
            base_url=base_url,
            api_key=api_key,
            default_model=default_model,
        )
        self._cancelled = False

    async def run(
        self,
        prompt: str,
        workdir: str,
        sandbox: str = "read-only",
        model: str = "",
    ) -> AsyncIterator[RunnerEvent]:
        target_dir = Path(workdir).resolve()
        yield RunnerEvent(
            event_type="status",
            content=f"[DeepSeek Harness] 已接入目录 {target_dir} (沙箱: {sandbox})",
        )
        if self._cancelled:
            yield RunnerEvent(event_type="status", content="任务已被用户中止")
            return

        tree_summary = _scan_workspace_summary(target_dir)
        yield RunnerEvent(event_type="tool", content="已扫描工作区文件索引")

        full_prompt = (
            f"你是 DeepSeek Harness 工程智能体，当前工作目录 `{target_dir}`。\n"
            f"目录文件摘要：\n{tree_summary}\n\n"
            f"任务指令：\n{prompt}\n\n"
            "请输出简洁、可执行的中文分析结论或代码方案。"
        )
        result = await self._engine.generate(prompt=full_prompt, model=model)
        if self._cancelled:
            yield RunnerEvent(event_type="status", content="任务已被用户中止")
            return
        yield RunnerEvent(event_type="output", content=result.text)

    async def cancel(self) -> None:
        self._cancelled = True
