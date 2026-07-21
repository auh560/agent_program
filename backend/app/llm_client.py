import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from .config import get_settings


class Role(StrEnum):
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"


@dataclass(frozen=True)
class ChatMessage:
    role: Role
    content: str | list[dict[str, Any]]

    # 转成 OpenAI-compatible API 需要的消息字典格式。
    def to_dict(self) -> dict[str, Any]:
        return {
            "role": self.role.value,
            "content": self.content,
        }


@dataclass(frozen=True)
class LLMResult:
    answer: str
    finish_reason: str | None
    usage: dict[str, Any]
    elapsed_seconds: float


class ConfigError(Exception):
    pass


class LLMAPIError(Exception):
    pass


class LLMResponseError(Exception):
    pass


# 统一封装大模型聊天接口调用。
def call_llm(
    messages: list[ChatMessage],
    temperature: float | None = None,
    max_tokens: int | None = None,
    model: str | None = None,
) -> LLMResult:
    settings = get_settings()

    if not settings.openai_api_key:
        raise ConfigError("Missing OPENAI_API_KEY environment variable.")

    # 未传入 temperature/max_tokens 时，使用项目默认配置。
    request_body = {
        "model": model or settings.openai_model,
        "messages": [message.to_dict() for message in messages],
        "temperature": settings.temperature if temperature is None else temperature,
        "max_tokens": settings.max_tokens if max_tokens is None else max_tokens,
    }

    data = json.dumps(request_body).encode("utf-8")#encode转化为字节数据
    request = urllib.request.Request(
        url=f"{settings.openai_base_url}/chat/completions",
        data=data,
        method="POST",
        headers={
            "Authorization": f"Bearer {settings.openai_api_key}",
            "Content-Type": "application/json",
        },
    )

    start_time = time.perf_counter()

    try:
        # urlopen 会真正发起 HTTP 请求，timeout 避免服务长时间卡住。
        with urllib.request.urlopen(request, timeout=60) as response:
            response_body = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        error_body = exc.read().decode("utf-8", errors="replace")
        raise LLMAPIError(f"API request failed: HTTP {exc.code}\n{error_body}") from exc
    except urllib.error.URLError as exc:
        raise LLMAPIError(f"API request failed: {exc.reason}") from exc

    elapsed_seconds = time.perf_counter() - start_time

    try:
        # OpenAI-compatible 返回一般是 choices[0].message.content。
        result = json.loads(response_body)
        choice = result["choices"][0]
        answer = choice["message"]["content"]
    except (json.JSONDecodeError, KeyError, IndexError, TypeError) as exc:
        raise LLMResponseError("Invalid model response format.") from exc

    return LLMResult(
        answer=answer,
        finish_reason=choice.get("finish_reason"),
        usage=result.get("usage", {}),
        elapsed_seconds=elapsed_seconds,
    )
