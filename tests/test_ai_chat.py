"""AI 对话安全边界与临时上下文的回归测试。"""

from __future__ import annotations

import json
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError

from fastapi import HTTPException
from pydantic import ValidationError

from app.api.ai_chat import ChatReply, ChatRequest, delete_chat_conversation
from app.core.ai_client import AiUpstreamError, complete_chat
from app.core.ai_context import AiContextStore


class _Response:
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def read(self, limit=-1):
        return json.dumps({"choices": [{"message": {"role": "assistant", "content": "回答"}}]}).encode()


class _Opener:
    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.request = None

    def open(self, request, timeout):
        self.request = request
        if self.error:
            raise self.error
        return self.response


class AiChatTests(unittest.TestCase):
    def test_request_rejects_extra_configuration_and_requires_user_last(self):
        with self.assertRaises(ValidationError):
            ChatRequest.model_validate({"messages": [{"role": "user", "content": "hi"}], "apiKey": "secret"})
        with self.assertRaises(ValidationError):
            ChatRequest.model_validate({"messages": [{"role": "assistant", "content": "hi"}]})

    def test_reply_keeps_conversation_id_for_frontend_continuation(self):
        reply = ChatReply.model_validate({
            "accountId": "account-a",
            "conversationId": "conversation-a",
            "message": {"role": "assistant", "content": "回答"},
        })
        self.assertEqual(reply.conversationId, "conversation-a")

    def test_request_enforces_message_and_context_limits(self):
        with self.assertRaises(ValidationError):
            ChatRequest.model_validate({"messages": [{"role": "user", "content": " "}]})
        with self.assertRaises(ValidationError):
            ChatRequest.model_validate({"messages": [{"role": "user", "content": "x" * 32001}]})

    def test_context_isolated_by_session_and_single_user_starts_new_conversation(self):
        store = AiContextStore()
        first = [{"role": "user", "content": "第一问"}]
        self.assertEqual(store.context_for("session-a", first), first)
        store.append_assistant("session-a", "第一答")
        continued = first + [{"role": "assistant", "content": "第一答"}, {"role": "user", "content": "第二问"}]
        self.assertEqual(store.context_for("session-a", continued), continued)
        self.assertEqual(store.context_for("session-b", [{"role": "user", "content": "另一会话"}]), [{"role": "user", "content": "另一会话"}])
        store.context_for("session-a", [{"role": "user", "content": "新对话"}])
        store.discard_session("session-a")
        self.assertEqual(store.context_for("session-a", [{"role": "user", "content": "退出后"}]), [{"role": "user", "content": "退出后"}])

    def test_clear_conversation_scopes_delete_to_account_and_conversation(self):
        store = AiContextStore()
        connection = MagicMock()
        connection.execute.return_value.rowcount = 1

        self.assertTrue(store.clear_conversation(connection, 'account-a', 'conversation-a'))
        statement, params = connection.execute.call_args.args
        self.assertIn('account_id = :account_id AND conversation_id = :conversation_id', str(statement))
        self.assertEqual(params, {'account_id': 'account-a', 'conversation_id': 'conversation-a'})

    def test_delete_conversation_returns_not_found_without_leaking_foreign_context(self):
        request = SimpleNamespace(query_params={})
        user = SimpleNamespace(id='account-a')
        engine = MagicMock()
        with patch('app.api.ai_chat.auth_settings', return_value=(None, engine, None, None)), \
                patch('app.api.ai_chat.ai_context_store.clear_conversation', return_value=False):
            with self.assertRaises(HTTPException) as error:
                delete_chat_conversation(request, 'conversation-a', user)
        self.assertEqual(error.exception.status_code, 404)
    def test_client_sends_saved_model_and_key_only_upstream(self):
        opener = _Opener(response=_Response())
        with patch("app.core.ai_client.request_base_url", return_value="https://llm.example/v1"), patch("app.core.ai_client.build_opener", return_value=opener):
            result = complete_chat(
                provider="openai_compatible", base_url="https://llm.example/v1", model="demo-model",
                api_key="secret-key", messages=[{"role": "user", "content": "hello"}],
            )
        self.assertEqual(result, "回答")
        self.assertEqual(opener.request.get_header("Authorization"), "Bearer secret-key")
        payload = json.loads(opener.request.data)
        self.assertEqual(payload["model"], "demo-model")
        self.assertEqual(payload["messages"], [{"role": "user", "content": "hello"}])
        self.assertFalse("secret-key" in json.dumps(payload))

    def test_client_maps_upstream_auth_failure_without_body(self):
        opener = _Opener(error=HTTPError("https://llm.example/v1/chat/completions", 401, "unauthorized", {}, None))
        with patch("app.core.ai_client.request_base_url", return_value="https://llm.example/v1"), patch("app.core.ai_client.build_opener", return_value=opener):
            with self.assertRaises(AiUpstreamError) as error:
                complete_chat(
                    provider="openai_compatible", base_url="https://llm.example/v1", model="demo-model",
                    api_key="secret-key", messages=[{"role": "user", "content": "hello"}],
                )
        self.assertEqual(error.exception.status_code, 502)
        self.assertNotIn("secret-key", str(error.exception))


if __name__ == "__main__":
    unittest.main()
