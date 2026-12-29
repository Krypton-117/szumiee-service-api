"""OpenAI-compatible 非流式模型客户端。

客户端只接受已由服务端解析的配置；不会把上游原始响应或 API Key 暴露给调用方。
"""

from __future__ import annotations

import json
import socket
from collections.abc import Mapping, Sequence
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from app.core.model_api_security import request_base_url


class AiUpstreamError(RuntimeError):
    """模型上游失败，携带对外安全的 HTTP 状态。"""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def _extract_content(payload: object) -> str:
    if not isinstance(payload, Mapping):
        raise AiUpstreamError(502, "模型服务返回格式无效")
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], Mapping):
        raise AiUpstreamError(502, "模型服务返回格式无效")
    message = choices[0].get("message")
    if not isinstance(message, Mapping) or message.get("role") not in {None, "assistant"}:
        raise AiUpstreamError(502, "模型服务返回格式无效")
    content = message.get("content")
    if not isinstance(content, str) or not content.strip():
        raise AiUpstreamError(502, "模型服务未返回有效内容")
    return content.strip()


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def complete_chat(
    *, provider: str, base_url: str | None, model: str, api_key: str,
    messages: Sequence[Mapping[str, str]], timeout: float = 90,
) -> str:
    """向已保存配置对应的模型服务发起一次非流式对话。"""

    url = request_base_url(provider, base_url).rstrip("/") + "/chat/completions"
    body = json.dumps(
        {"model": model, "messages": list(messages), "stream": False},
        ensure_ascii=False,
    ).encode("utf-8")
    request = Request(
        url,
        data=body,
        headers={
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
            "User-Agent": "szumiee-service-api/0.1",
        },
        method="POST",
    )
    try:
        with build_opener(_NoRedirect()).open(request, timeout=timeout) as response:
            if response.status < 200 or response.status >= 300:
                raise AiUpstreamError(502, "模型服务暂不可用")
            raw = response.read(2 * 1024 * 1024 + 1)
            if len(raw) > 2 * 1024 * 1024:
                raise AiUpstreamError(502, "模型服务响应过大")
            try:
                payload = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                raise AiUpstreamError(502, "模型服务返回格式无效") from None
            return _extract_content(payload)
    except AiUpstreamError:
        raise
    except HTTPError as error:
        if error.code in {301, 302, 303, 307, 308}:
            raise AiUpstreamError(502, "模型服务不允许重定向") from None
        if error.code in {401, 403}:
            raise AiUpstreamError(502, "模型服务鉴权失败") from None
        if error.code == 429:
            raise AiUpstreamError(429, "模型服务请求过于频繁") from None
        raise AiUpstreamError(502, "模型服务暂不可用") from None
    except (TimeoutError, socket.timeout):
        raise AiUpstreamError(504, "模型响应超时") from None
    except URLError:
        raise AiUpstreamError(502, "无法连接模型服务") from None
    except OSError:
        raise AiUpstreamError(502, "无法连接模型服务") from None


__all__ = ["AiUpstreamError", "complete_chat"]
