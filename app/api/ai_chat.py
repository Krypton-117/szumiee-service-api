"""当前登录账号的 AI 对话接口。"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Request
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictStr, field_validator, model_validator
from sqlalchemy.exc import SQLAlchemyError

from app.api.auth import AuthRoute, Identity, auth_settings, me
from app.api.settings import _encryption_key, _read_model_row
from app.core.ai_client import AiUpstreamError, complete_chat
from app.core.ai_context import ai_context_store
from app.core.model_api_security import (
    ModelApiSecurityError, ModelApiUnavailableError, decrypt_key, normalize_base_url, validate_provider,
)


router = APIRouter(prefix="/api/v1/me/chat", tags=["ai-chat"], route_class=AuthRoute)
CHAT_MAX_MESSAGES = 40
CHAT_MAX_MESSAGE_CHARS = 16000
CHAT_MAX_CONTEXT_CHARS = 32000


class AiChatMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant"]
    content: StrictStr = Field(max_length=CHAT_MAX_MESSAGE_CHARS)

    @field_validator("content")
    @classmethod
    def non_empty_content(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("消息内容不能为空")
        return value


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    messages: list[AiChatMessage] = Field(min_length=1, max_length=CHAT_MAX_MESSAGES)
    conversationId: str | None = Field(default=None, max_length=128)
    newConversation: StrictBool = False

    @model_validator(mode="after")
    def validate_context(self) -> "ChatRequest":
        if self.messages[-1].role != "user":
            raise ValueError("最后一条消息必须来自 user")
        if sum(len(item.content) for item in self.messages) > CHAT_MAX_CONTEXT_CHARS:
            raise ValueError("消息上下文过长")
        return self


class ChatReply(BaseModel):
    accountId: str
    conversationId: str
    message: AiChatMessage


class SavedChatContext(BaseModel):
    accountId: str
    conversationId: str | None
    messages: list[AiChatMessage]
    updatedAt: datetime | None


def _saved_model(request: Request, account_id: str) -> tuple[str, str, str | None, str]:
    fernet = _encryption_key(request)
    _, engine, _, _ = auth_settings(request)
    try:
        with engine.connect() as connection:
            row = _read_model_row(connection, account_id)
        if row is None:
            raise HTTPException(409, "当前账号尚未配置模型")
        api_key = decrypt_key(fernet, row["api_key_ciphertext"])
        provider = validate_provider(row["provider"])
        base_url = normalize_base_url(provider, row["base_url"])
        return provider, row["model"], base_url, api_key
    except HTTPException:
        raise
    except ModelApiSecurityError:
        raise HTTPException(503, "模型 API 配置暂不可用") from None
    except ModelApiUnavailableError:
        raise HTTPException(503, "模型 API 配置暂不可用") from None
    except SQLAlchemyError:
        raise HTTPException(503, "模型 API 配置暂不可用") from None


@router.get("/context", response_model=SavedChatContext)
def read_chat_context(request: Request, user: Identity = Depends(me)) -> SavedChatContext:
    if request.query_params:
        raise HTTPException(422, "上下文接口不接受查询参数")
    _, engine, _, _ = auth_settings(request)
    try:
        with engine.connect() as connection:
            conversation_id, messages, updated_at = ai_context_store.read(connection, user.id)
    except SQLAlchemyError:
        raise HTTPException(503, "AI 上下文暂不可用") from None
    return SavedChatContext(accountId=user.id, conversationId=conversation_id, messages=messages, updatedAt=updated_at)


@router.delete("/context")
def delete_chat_context(request: Request, user: Identity = Depends(me)):
    if request.query_params:
        raise HTTPException(422, "上下文接口不接受查询参数")
    _, engine, _, _ = auth_settings(request)
    try:
        with engine.begin() as connection:
            deleted = ai_context_store.clear_account(connection, user.id)
    except SQLAlchemyError:
        raise HTTPException(503, "AI 上下文暂不可用") from None
    return {"deleted": deleted}


@router.delete("/context/{conversation_id}")
def delete_chat_conversation(
    request: Request,
    conversation_id: str = Path(min_length=1, max_length=128),
    user: Identity = Depends(me),
):
    """删除当前账号拥有的一条持久化 AI 会话；不存在时不泄露其他账号信息。"""

    if request.query_params:
        raise HTTPException(422, "上下文接口不接受查询参数")
    _, engine, _, _ = auth_settings(request)
    try:
        with engine.begin() as connection:
            deleted = ai_context_store.clear_conversation(connection, user.id, conversation_id)
    except SQLAlchemyError:
        raise HTTPException(503, "AI 上下文暂不可用") from None
    if not deleted:
        raise HTTPException(404, "会话不存在")
    return {"deleted": True, "conversationId": conversation_id}


@router.post("/completions", response_model=ChatReply)
def create_completion(body: ChatRequest, request: Request, user: Identity = Depends(me)) -> ChatReply:
    if request.query_params:
        raise HTTPException(422, "对话接口不接受查询参数")
    provider, model, base_url, api_key = _saved_model(request, user.id)
    messages = [item.model_dump() for item in body.messages]
    _, engine, _, _ = auth_settings(request)
    try:
        # 持有账号行锁直到上游成功或失败，避免同一账号并发请求互相覆盖上下文。
        with engine.begin() as connection:
            conversation_id, selected = ai_context_store.context_for(
                connection, user.id, body.conversationId, messages, new_conversation=body.newConversation,
            )
            try:
                content = complete_chat(
                    provider=provider, base_url=base_url, model=model, api_key=api_key, messages=selected,
                )
            except AiUpstreamError as error:
                raise HTTPException(error.status_code, error.message) from None
            except ModelApiSecurityError:
                raise HTTPException(503, "模型 API 配置暂不可用") from None
            ai_context_store.append_assistant(connection, user.id, conversation_id, content)
    except HTTPException:
        raise
    except SQLAlchemyError:
        raise HTTPException(503, "AI 上下文暂不可用") from None
    return ChatReply(
        accountId=user.id,
        conversationId=conversation_id,
        message=AiChatMessage(role="assistant", content=content),
    )


__all__ = ["router"]
