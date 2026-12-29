"""按账号持久化 AI 对话上下文。

上下文绑定业务账号而不是登录会话，退出登录不会清理。每次新建对话只创建
一条新的账号会话记录，旧记录保留，账号本人可单独删除会话或清空全部上下文。
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping, Sequence
from datetime import datetime
from threading import RLock
from typing import Any
from uuid import uuid4

import sqlalchemy as sa

from app.core.accounts import BUSINESS_SCHEMA

_SCHEMA = os.environ.get("BUSINESS_SCHEMA", BUSINESS_SCHEMA)
if not _SCHEMA.replace("_", "a").isalnum() or not (_SCHEMA[0].isalpha() or _SCHEMA[0] == "_"):
    raise ValueError("BUSINESS_SCHEMA 只能包含标准 SQL 标识符字符")
TABLE = f'"{_SCHEMA}"."account_ai_context"'


class AiContextStore:
    """以账号和 conversation_id 读写持久化上下文。"""

    def __init__(self) -> None:
        self._legacy: dict[str, list[dict[str, str]]] = {}
        self._legacy_lock = RLock()

    @staticmethod
    def _copy(messages: Sequence[Mapping[str, str]]) -> list[dict[str, str]]:
        return [{"role": str(item["role"]), "content": str(item["content"])} for item in messages]

    @staticmethod
    def _decode(value: Any) -> list[dict[str, str]]:
        if isinstance(value, str):
            value = json.loads(value)
        if not isinstance(value, list):
            return []
        return [
            {"role": item["role"], "content": item["content"]}
            for item in value
            if isinstance(item, Mapping)
            and item.get("role") in {"user", "assistant"}
            and isinstance(item.get("content"), str)
        ]

    @staticmethod
    def _payload(messages: Sequence[Mapping[str, str]]) -> str:
        return json.dumps(AiContextStore._copy(messages), ensure_ascii=False, separators=(",", ":"))

    def _read_locked(self, connection, account_id: str, conversation_id: str) -> list[dict[str, str]] | None:
        row = connection.execute(sa.text(f"""
            SELECT messages
            FROM {TABLE}
            WHERE account_id = :account_id AND conversation_id = :conversation_id
            FOR UPDATE
        """), {"account_id": account_id, "conversation_id": conversation_id}).mappings().one_or_none()
        return None if row is None else self._decode(row["messages"])

    def _latest_id(self, connection, account_id: str) -> str | None:
        return connection.execute(sa.text(f"""
            SELECT conversation_id
            FROM {TABLE}
            WHERE account_id = :account_id
            ORDER BY updated_at DESC, conversation_id
            LIMIT 1
        """), {"account_id": account_id}).scalar_one_or_none()

    def _matching_id(
        self, connection, account_id: str, incoming: Sequence[Mapping[str, str]],
    ) -> str | None:
        """在旧前端未回传 conversationId 时按上下文前缀恢复会话。

        历史页先读取消息，再发送第一条追加消息；旧前端的这一次请求没有
        把列表项 id 带回 completions。只在同一账号内寻找最长时间最近的
        消息前缀，避免把历史会话误写到另一账号。
        """

        rows = connection.execute(sa.text(f"""
            SELECT conversation_id, messages
            FROM {TABLE}
            WHERE account_id = :account_id
            ORDER BY updated_at DESC, conversation_id
        """), {"account_id": account_id}).mappings().all()
        incoming_copy = self._copy(incoming)
        for row in rows:
            previous = self._decode(row["messages"])
            if previous and len(incoming_copy) >= len(previous) and incoming_copy[:len(previous)] == previous:
                return str(row["conversation_id"])
        return None

    def _owner(self, connection, conversation_id: str) -> str | None:
        return connection.execute(sa.text(f"""
            SELECT account_id FROM {TABLE} WHERE conversation_id = :conversation_id
        """), {"conversation_id": conversation_id}).scalar_one_or_none()

    def context_for(
        self, connection, account_id: str | Sequence[Mapping[str, str]], conversation_id: str | None = None,
        messages: Sequence[Mapping[str, str]] | None = None, *, new_conversation: bool = False,
    ) -> tuple[str, list[dict[str, str]]]:
        """保存本次请求的上下文并返回实际会话标识与模型消息。"""

        if messages is None:
            # 兼容旧测试用的 ``context_for(session_id, messages)`` 签名。
            session_id = str(connection)
            incoming = self._copy(account_id)
            with self._legacy_lock:
                self._legacy[session_id] = incoming
                return [dict(item) for item in incoming]

        incoming = self._copy(messages)
        requested_id = (conversation_id or "").strip()
        if requested_id:
            actual_id = requested_id
        elif new_conversation:
            actual_id = str(uuid4())
        else:
            actual_id = self._matching_id(connection, account_id, incoming)
            actual_id = actual_id or self._latest_id(connection, account_id) or str(uuid4())
        if self._owner(connection, actual_id) not in {None, account_id}:
            actual_id = str(uuid4())
        previous = None if new_conversation else self._read_locked(connection, account_id, actual_id)
        # 客户端发送完整可见上下文；不匹配时切换当前记录内容，但从不删除旧会话。
        selected = incoming
        if previous is not None:
            is_extension = len(incoming) >= len(previous) and incoming[:len(previous)] == previous
            if not is_extension:
                selected = incoming
        connection.execute(sa.text(f"""
            INSERT INTO {TABLE} (conversation_id, account_id, messages, created_at, updated_at)
            VALUES (:conversation_id, :account_id, CAST(:messages AS jsonb), now(), now())
            ON CONFLICT (conversation_id) DO UPDATE SET
                messages = EXCLUDED.messages, updated_at = now()
        """), {
            "conversation_id": actual_id, "account_id": account_id, "messages": self._payload(selected),
        })
        return actual_id, selected

    def append_assistant(self, connection, account_id: str, conversation_id: str | None = None, content: str | None = None) -> None:
        """在上游成功后把 assistant 回复原子追加到对应账号会话。"""

        if content is None:
            with self._legacy_lock:
                current = self._legacy.get(str(connection))
                if current is not None:
                    current.append({"role": "assistant", "content": str(account_id if conversation_id is None else conversation_id)})
            return
        if conversation_id is None:
            return
        current = self._read_locked(connection, account_id, conversation_id)
        if current is None:
            return
        current.append({"role": "assistant", "content": content})
        connection.execute(sa.text(f"""
            UPDATE {TABLE}
            SET messages = CAST(:messages AS jsonb), updated_at = now()
            WHERE account_id = :account_id AND conversation_id = :conversation_id
        """), {
            "account_id": account_id, "conversation_id": conversation_id, "messages": self._payload(current),
        })

    def read(self, connection, account_id: str) -> tuple[str | None, list[dict[str, str]], datetime | None]:
        row = connection.execute(sa.text(f"""
            SELECT conversation_id, messages, updated_at
            FROM {TABLE}
            WHERE account_id = :account_id
            ORDER BY updated_at DESC, conversation_id
            LIMIT 1
        """), {"account_id": account_id}).mappings().one_or_none()
        if row is None:
            return None, [], None
        return row["conversation_id"], self._decode(row["messages"]), row["updated_at"]

    def clear_account(self, connection, account_id: str) -> bool:
        result = connection.execute(sa.text(f"DELETE FROM {TABLE} WHERE account_id = :account_id"), {"account_id": account_id})
        return bool(result.rowcount)

    def clear_conversation(self, connection, account_id: str, conversation_id: str) -> bool:
        """只删除当前账号拥有的指定会话。"""

        result = connection.execute(sa.text(f"""
            DELETE FROM {TABLE}
            WHERE account_id = :account_id AND conversation_id = :conversation_id
        """), {"account_id": account_id, "conversation_id": conversation_id})
        return bool(result.rowcount)

    def discard_session(self, session_id: str) -> None:
        with self._legacy_lock:
            self._legacy.pop(session_id, None)

    def clear(self) -> None:
        with self._legacy_lock:
            self._legacy.clear()


ai_context_store = AiContextStore()

__all__ = ["AiContextStore", "ai_context_store"]
