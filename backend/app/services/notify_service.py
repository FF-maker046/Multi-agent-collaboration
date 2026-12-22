"""远程审批 Webhook 通知服务（兼容飞书 / 钉钉 / 企业微信 / 通用 JSON）。"""

from __future__ import annotations

import httpx

from app.config import load_settings


def _build_webhook_payload(url: str, title: str, body: str) -> dict[str, object]:
    lowered = url.lower()
    full_text = f"{title}\n{body}".strip()
    if "open.feishu.cn" in lowered or "larksuite.com" in lowered:
        return {"msg_type": "text", "content": {"text": full_text}}
    if "oapi.dingtalk.com" in lowered or "qyapi.weixin.qq.com" in lowered:
        return {"msgtype": "text", "text": {"content": full_text}}
    return {"title": title, "text": body, "content": full_text}


async def send_webhook_notification(
    title: str,
    body: str,
    url_override: str | None = None,
) -> tuple[bool, int | None, str]:
    """向已配置的 Webhook 地址发送文本通知，绝不向外抛异常以免阻塞主流程。"""
    settings = load_settings()
    target_url = (url_override if url_override is not None else settings.webhook_url).strip()
    if not target_url:
        return False, None, "未配置 Webhook URL"

    payload = _build_webhook_payload(target_url, title, body)
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.post(target_url, json=payload)
        ok = 200 <= resp.status_code < 300
        if ok:
            return True, resp.status_code, f"推送成功 (HTTP {resp.status_code})"
        return False, resp.status_code, f"推送失败 (HTTP {resp.status_code}): {resp.text[:200]}"
    except Exception as exc:
        return False, None, f"推送异常：{exc}"
