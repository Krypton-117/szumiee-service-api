"""设置页的会话隔离接口。"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

import sqlalchemy as sa
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.exc import SQLAlchemyError

from app.api.auth import AuthRoute, Identity, auth_settings, me
from app.core.accounts import BUSINESS_SCHEMA
from app.core.model_api_security import (
    ModelApiSecurityError,
    ModelApiUnavailableError,
    build_fernet,
    compare_target,
    decrypt_key,
    encrypt_key,
    mask_key,
    normalize_base_url,
    test_connection,
    validate_provider,
)

router = APIRouter(prefix="/api/v1/me", tags=["settings"], route_class=AuthRoute)
SCHEMA = "\"" + BUSINESS_SCHEMA + "\""


class NotificationInput(BaseModel):
    master: bool
    forum: bool
    learning: bool
    agent: bool


class NotificationSettings(NotificationInput):
    accountId: str
    updatedAt: datetime | None


class AssociationProfile(BaseModel):
    accountId: str
    configured: bool
    name: str | None
    summary: str | None
    description: str | None
    contact: str | None
    updatedAt: datetime | None



AppearanceTheme = Literal["light", "dark"]
AppearanceLayout = Literal["standard", "wide"]


class AppearanceInput(BaseModel):
    theme: AppearanceTheme
    layout: AppearanceLayout


class AppearanceSettings(AppearanceInput):
    accountId: str
ModelProvider = Literal["openai", "deepseek", "openai_compatible"]


class ModelApiInput(BaseModel):
    provider: ModelProvider
    model: str = Field(min_length=1, max_length=128)
    baseUrl: str | None = Field(default=None, max_length=2048)
    apiKey: str | None = Field(default=None, max_length=4096)

    @field_validator("model")
    @classmethod
    def clean_model(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("模型名称不能为空")
        return value

    @field_validator("apiKey")
    @classmethod
    def clean_key(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class ModelApiConfig(BaseModel):
    accountId: str
    available: bool
    configured: bool
    provider: ModelProvider | None
    model: str | None
    baseUrl: str | None
    apiKeyConfigured: bool
    apiKeyMasked: str | None
    status: Literal["configured", "not_configured", "unavailable"]
    updatedAt: datetime | None


class ModelApiTestResult(BaseModel):
    ok: bool
    status: str
    message: str


def _no_query(request: Request) -> None:
    if request.query_params:
        raise HTTPException(422, "设置接口不接受查询参数")


def _engine(request: Request):
    _, engine, _, _ = auth_settings(request)
    return engine


def _encryption_key(request: Request):
    settings = request.app.state.settings
    raw = settings.model_api_encryption_key.get_secret_value() if settings.model_api_encryption_key else None
    try:
        return build_fernet(raw)
    except ModelApiUnavailableError:
        raise HTTPException(503, "模型 API 配置暂不可用") from None


def _model_summary(request: Request, account_id: str, row) -> ModelApiConfig:
    fernet = _encryption_key(request)
    if row is None:
        return ModelApiConfig(
            accountId=account_id, available=True, configured=False, provider=None,
            model=None, baseUrl=None, apiKeyConfigured=False, apiKeyMasked=None,
            status="not_configured", updatedAt=None,
        )
    try:
        key = decrypt_key(fernet, row["api_key_ciphertext"])
    except ModelApiUnavailableError:
        raise HTTPException(503, "模型 API 配置暂不可用") from None
    return ModelApiConfig(
        accountId=account_id, available=True, configured=True,
        provider=row["provider"], model=row["model"], baseUrl=row["base_url"],
        apiKeyConfigured=True, apiKeyMasked=mask_key(key), status="configured",
        updatedAt=row["updated_at"],
    )


@router.get("/appearance", response_model=AppearanceSettings)
def read_appearance(request: Request, user: Identity = Depends(me)):
    _no_query(request)
    try:
        with _engine(request).connect() as connection:
            row = connection.execute(sa.text(f"""
                SELECT theme, layout
                FROM {SCHEMA}.account WHERE account_id = :account_id
            """), {"account_id": user.id}).mappings().one_or_none()
    except SQLAlchemyError:
        raise HTTPException(503, "外观设置暂不可用") from None
    if row is None:
        raise HTTPException(503, "外观设置暂不可用")
    return AppearanceSettings(accountId=user.id, theme=row["theme"], layout=row["layout"])


@router.put("/appearance", response_model=AppearanceSettings)
def save_appearance(body: AppearanceInput, request: Request, user: Identity = Depends(me)):
    _no_query(request)
    try:
        with _engine(request).begin() as connection:
            row = connection.execute(sa.text(f"""
                UPDATE {SCHEMA}.account
                SET theme = :theme, layout = :layout
                WHERE account_id = :account_id
                RETURNING theme, layout
            """), {**body.model_dump(), "account_id": user.id}).mappings().one_or_none()
    except SQLAlchemyError:
        raise HTTPException(503, "外观设置暂不可用") from None
    if row is None:
        raise HTTPException(503, "外观设置暂不可用")
    return AppearanceSettings(accountId=user.id, theme=row["theme"], layout=row["layout"])

@router.get("/notification-preferences", response_model=NotificationSettings)
def read_notification_preferences(request: Request, user: Identity = Depends(me)):
    _no_query(request)
    try:
        with _engine(request).connect() as connection:
            row = connection.execute(sa.text(f'''
                SELECT notify_master, notify_forum, notify_learning, notify_agent, notification_updated_at
                FROM {SCHEMA}.account WHERE account_id = :account_id
            '''), {"account_id": user.id}).mappings().one_or_none()
    except SQLAlchemyError:
        raise HTTPException(503, "通知偏好暂不可用") from None
    if row is None:
        raise HTTPException(503, "通知偏好暂不可用")
    return NotificationSettings(
        accountId=user.id, master=row["notify_master"], forum=row["notify_forum"],
        learning=row["notify_learning"], agent=row["notify_agent"],
        updatedAt=row["notification_updated_at"],
    )


@router.put("/notification-preferences", response_model=NotificationSettings)
def save_notification_preferences(body: NotificationInput, request: Request, user: Identity = Depends(me)):
    _no_query(request)
    now = datetime.now(timezone.utc)
    try:
        with _engine(request).begin() as connection:
            row = connection.execute(sa.text(f'''
                UPDATE {SCHEMA}.account
                SET notify_master = :master, notify_forum = :forum,
                    notify_learning = :learning, notify_agent = :agent,
                    notification_updated_at = :updated_at
                WHERE account_id = :account_id
                RETURNING notify_master, notify_forum, notify_learning, notify_agent, notification_updated_at
            '''), {**body.model_dump(), "account_id": user.id, "updated_at": now}).mappings().one_or_none()
    except SQLAlchemyError:
        raise HTTPException(503, "通知偏好暂不可用") from None
    if row is None:
        raise HTTPException(503, "通知偏好暂不可用")
    return NotificationSettings(accountId=user.id, master=row["notify_master"], forum=row["notify_forum"],
                                learning=row["notify_learning"], agent=row["notify_agent"],
                                updatedAt=row["notification_updated_at"])


@router.get("/association-profile", response_model=AssociationProfile)
def read_association_profile(request: Request, user: Identity = Depends(me)):
    _no_query(request)
    try:
        with _engine(request).connect() as connection:
            row = connection.execute(sa.text(f'''
                SELECT name, summary, description, contact, updated_at
                FROM {SCHEMA}.association_profile WHERE profile_id = 'default'
            ''')).mappings().one_or_none()
    except SQLAlchemyError:
        raise HTTPException(503, "协会资料暂不可用") from None
    if row is None:
        return AssociationProfile(accountId=user.id, configured=False, name=None, summary=None,
                                  description=None, contact=None, updatedAt=None)
    configured = any(isinstance(row[key], str) and row[key].strip() for key in ("name", "summary", "description", "contact"))
    return AssociationProfile(accountId=user.id, configured=configured, name=row["name"], summary=row["summary"],
                              description=row["description"], contact=row["contact"], updatedAt=row["updated_at"])


def _read_model_row(connection, account_id: str):
    return connection.execute(sa.text(f'''
        SELECT provider, model, base_url, api_key_ciphertext, created_at, updated_at
        FROM {SCHEMA}.account_model_api_config WHERE account_id = :account_id
    '''), {"account_id": account_id}).mappings().one_or_none()


@router.get("/model-api-config", response_model=ModelApiConfig)
def read_model_api_config(request: Request, user: Identity = Depends(me)):
    _no_query(request)
    try:
        with _engine(request).connect() as connection:
            row = _read_model_row(connection, user.id)
        return _model_summary(request, user.id, row)
    except HTTPException:
        raise
    except SQLAlchemyError:
        raise HTTPException(503, "模型 API 配置暂不可用") from None


@router.post("/model-api-config/test", response_model=ModelApiTestResult)
def test_model_api_config(body: ModelApiInput, request: Request, user: Identity = Depends(me)):
    _no_query(request)
    try:
        provider = validate_provider(body.provider)
        base_url = normalize_base_url(provider, body.baseUrl)
    except ModelApiSecurityError as error:
        raise HTTPException(422, str(error)) from None
    fernet = _encryption_key(request)
    try:
        with _engine(request).connect() as connection:
            row = _read_model_row(connection, user.id)
        api_key = body.apiKey
        if not api_key and row is not None and compare_target(row["provider"], row["base_url"], provider, base_url):
            api_key = decrypt_key(fernet, row["api_key_ciphertext"])
        if not api_key:
            raise HTTPException(422, "请提供 API Key")
        ok, message = test_connection(provider, base_url, api_key)
        return ModelApiTestResult(ok=ok, status="tested" if ok else "failed", message=message)
    except HTTPException:
        raise
    except ModelApiSecurityError as error:
        raise HTTPException(422, str(error)) from None
    except ModelApiUnavailableError:
        raise HTTPException(503, "模型 API 配置暂不可用") from None
    except SQLAlchemyError:
        raise HTTPException(503, "模型 API 配置暂不可用") from None


@router.put("/model-api-config", response_model=ModelApiConfig)
def save_model_api_config(body: ModelApiInput, request: Request, user: Identity = Depends(me)):
    _no_query(request)
    try:
        provider = validate_provider(body.provider)
        base_url = normalize_base_url(provider, body.baseUrl)
    except ModelApiSecurityError as error:
        raise HTTPException(422, str(error)) from None
    fernet = _encryption_key(request)
    try:
        with _engine(request).begin() as connection:
            row = _read_model_row(connection, user.id)
            same_target = row is not None and compare_target(row["provider"], row["base_url"], provider, base_url)
            if row is None and not body.apiKey:
                raise HTTPException(422, "首次保存必须提供 API Key")
            if row is not None and not same_target and not body.apiKey:
                raise HTTPException(422, "更换服务商或地址时必须重新提供 API Key")
            ciphertext = encrypt_key(fernet, body.apiKey) if body.apiKey else row["api_key_ciphertext"]
            saved = connection.execute(sa.text(f'''
                INSERT INTO {SCHEMA}.account_model_api_config
                    (account_id, provider, model, base_url, api_key_ciphertext, created_at, updated_at)
                VALUES (:account_id, :provider, :model, :base_url, :ciphertext, now(), now())
                ON CONFLICT (account_id) DO UPDATE SET
                    provider = EXCLUDED.provider, model = EXCLUDED.model,
                    base_url = EXCLUDED.base_url, api_key_ciphertext = EXCLUDED.api_key_ciphertext,
                    updated_at = now()
                RETURNING provider, model, base_url, api_key_ciphertext, created_at, updated_at
            '''), {"account_id": user.id, "provider": provider, "model": body.model,
                   "base_url": base_url, "ciphertext": ciphertext}).mappings().one()
        return _model_summary(request, user.id, saved)
    except HTTPException:
        raise
    except ModelApiSecurityError as error:
        raise HTTPException(422, str(error)) from None
    except ModelApiUnavailableError:
        raise HTTPException(503, "模型 API 配置暂不可用") from None
    except SQLAlchemyError:
        raise HTTPException(503, "模型 API 配置暂不可用") from None


@router.delete("/model-api-config")
def delete_model_api_config(request: Request, user: Identity = Depends(me)):
    _no_query(request)
    try:
        with _engine(request).begin() as connection:
            connection.execute(sa.text(f'''
                DELETE FROM {SCHEMA}.account_model_api_config WHERE account_id = :account_id
            '''), {"account_id": user.id})
    except SQLAlchemyError:
        raise HTTPException(503, "模型 API 配置暂不可用") from None
    return {"deleted": True}
