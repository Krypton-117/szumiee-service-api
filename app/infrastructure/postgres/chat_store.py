"""PostgreSQL 历史聊天只读适配器。"""

from __future__ import annotations

import json
from collections.abc import Mapping

import sqlalchemy as sa

from app.api.chat_history import ChatCounts, ChatHeader, ChatItem, ChatMessage
from app.core.accounts import BUSINESS_SCHEMA


class PostgresChatStore:
    """按账号读取历史会话摘要和消息，持久化 AI 会话优先于旧演示数据。

    ``chat_session`` 是个人资料页早期的 7 天演示数据；AI 对话现在写入
    ``account_ai_context``，没有过期时间。为了不改动前端已有的历史接口，
    这里继续提供同一份 ``ChatStore`` 契约，并在存在 AI 会话时从新表读取。
    """

    _AI_TABLE = f"{BUSINESS_SCHEMA}.account_ai_context"
    _LEGACY_TABLE = f"{BUSINESS_SCHEMA}.chat_session"
    _LEGACY_MESSAGE_TABLE = f"{BUSINESS_SCHEMA}.chat_message"

    @staticmethod
    def _decode_context(value) -> list[dict[str, str]]:
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except (TypeError, ValueError):
                return []
        if not isinstance(value, list):
            return []
        return [
            {"role": item["role"], "content": item["content"]}
            for item in value
            if isinstance(item, Mapping)
            and item.get("role") in {"user", "assistant"}
            and isinstance(item.get("content"), str)
        ]

    @classmethod
    def _title(cls, messages: list[dict[str, str]]) -> str:
        for message in messages:
            if message["role"] != "user":
                continue
            text = " ".join(message["content"].split())
            if text:
                return text[:96] + ("…" if len(text) > 96 else "")
        return "AI 对话"

    @classmethod
    def _ai_rows(cls, connection, account: str):
        return connection.execute(sa.text(f"""
            select conversation_id, messages, updated_at
            from {cls._AI_TABLE}
            where account_id = :account
            order by updated_at desc, conversation_id
        """), {"account": account}).mappings().all()

    @classmethod
    def _ai_items(cls, rows, keyword: str) -> list[ChatItem]:
        keyword_casefold = keyword.casefold()
        items: list[ChatItem] = []
        for row in rows:
            messages = cls._decode_context(row["messages"])
            title = cls._title(messages)
            if keyword_casefold and keyword_casefold not in title.casefold():
                continue
            items.append(ChatItem(
                id=str(row["conversation_id"]),
                title=title,
                updatedAt=row["updated_at"],
                messageCount=len(messages),
                expired=False,
            ))
        return items

    @classmethod
    def _ai_header(cls, connection, account: str, identifier: str) -> tuple[ChatHeader, list[dict[str, str]]] | None:
        row = connection.execute(sa.text(f"""
            select messages
            from {cls._AI_TABLE}
            where conversation_id = :identifier and account_id = :account
        """), {"identifier": identifier, "account": account}).mappings().one_or_none()
        if row is None:
            return None
        messages = cls._decode_context(row["messages"])
        # persistent=True tells the route that this is not the legacy 7-day record.
        return ChatHeader(title=cls._title(messages), through=None, persistent=True), messages

    def counts(self, connection, account: str, keyword: str, now):
        """返回全量、可继续和标题匹配的会话数量。"""

        ai_rows = self._ai_rows(connection, account)
        if ai_rows:
            items = self._ai_items(ai_rows, keyword)
            return ChatCounts(total=len(ai_rows), continuable=len(ai_rows), matched=len(items))

        row = connection.execute(sa.text(f"""
            select count(*)::integer as total,
                   count(*) filter (where expires_at > :now)::integer as continuable,
                   count(*) filter (where :keyword = '' or title ilike ('%' || :keyword || '%'))::integer as matched
            from {self._LEGACY_TABLE}
            where account_id = :account
        """), {"account": account, "keyword": keyword, "now": now}).mappings().one()
        return ChatCounts(total=row['total'], continuable=row['continuable'], matched=row['matched'])

    def summaries(self, connection, account: str, keyword: str, now, limit: int, offset: int) -> list[ChatItem]:
        """按更新时间倒序返回本人会话摘要，不返回消息正文。"""

        ai_rows = self._ai_rows(connection, account)
        if ai_rows:
            return self._ai_items(ai_rows, keyword)[offset:offset + limit]

        rows = connection.execute(sa.text(f"""
            select session.id, session.title, session.updated_at, session.expires_at,
                   count(message.message_id)::integer as message_count
            from {self._LEGACY_TABLE} session
            left join {self._LEGACY_MESSAGE_TABLE} message
              on message.session_id = session.id
            where session.account_id = :account
              and (:keyword = '' or session.title ilike ('%' || :keyword || '%'))
            group by session.id, session.title, session.updated_at, session.expires_at
            order by session.updated_at desc, session.id
            limit :limit offset :offset
        """), {
            'account': account, 'keyword': keyword, 'now': now, 'limit': limit, 'offset': offset,
        }).mappings().all()
        return [ChatItem(
            id=row['id'],
            title=row['title'],
            updatedAt=row['updated_at'],
            messageCount=row['message_count'],
            expired=row['expires_at'] <= now,
        ) for row in rows]

    def header(self, connection, account: str, identifier: str) -> ChatHeader | None:
        """只返回本人会话的标题和原始截止时刻。"""

        persistent = self._ai_header(connection, account, identifier)
        if persistent is not None:
            return persistent[0]
        row = connection.execute(sa.text(f"""
            select title, expires_at as through
            from {self._LEGACY_TABLE}
            where id = :identifier and account_id = :account
        """), {'identifier': identifier, 'account': account}).mappings().one_or_none()
        return ChatHeader(title=row['title'], through=row['through']) if row else None

    def messages(self, connection, account: str, identifier: str) -> list[ChatMessage]:
        """只读本人会话中的用户和助手可见消息。"""

        persistent = self._ai_header(connection, account, identifier)
        if persistent is not None:
            _, messages = persistent
            return [ChatMessage(role=item['role'], text=item['content']) for item in messages]
        rows = connection.execute(sa.text(f"""
            select message.role, message.text
            from {self._LEGACY_MESSAGE_TABLE} message
            join {self._LEGACY_TABLE} session
              on session.id = message.session_id
            where session.id = :identifier and session.account_id = :account
            order by message.created_at, message.message_id
        """), {'identifier': identifier, 'account': account}).mappings().all()
        return [ChatMessage(role=row['role'], text=row['text']) for row in rows]
