"""服务平台唯一的应用装配：登录、个人页面、设置与 AI 对话。"""

from fastapi import FastAPI

from app.api.account_achievements import AccountAchievementStore
from app.api.account_certificates import AccountCertificateReader
from app.api.account_route_snapshot import AccountRouteSnapshot
from app.api.achievements import router as achievements_router
from app.api.ai_chat import router as ai_chat_router
from app.api.auth import router as auth_router
from app.api.certification import AccountApplicationReader, router as certification_router
from app.api.chat_history import router as chat_history_router
from app.api.health import router as health_router
from app.api.profile import router as profile_router
from app.api.profile_learning import router as profile_learning_router
from app.api.settings import router as settings_router
from app.core.config import Settings
from app.infrastructure.postgres.chat_store import PostgresChatStore
from app.infrastructure.postgres.profile_reader import PostgresProfileReader
from app.profile.service import ProfileService


def create_app(settings: Settings | None = None) -> FastAPI:
    """注册个人服务路由，并为同一个应用注入资料、认定、成就与历史会话读取器。"""

    settings = settings or Settings()
    app = FastAPI(title=settings.app_title, version="0.1.0")
    app.state.settings = settings
    reader = PostgresProfileReader()
    app.state.profile_reader = reader
    application_reader = AccountApplicationReader()
    app.state.application_reader = application_reader
    app.state.profile_service = ProfileService(reader, application_reader)
    app.state.route_snapshot = AccountRouteSnapshot()
    app.state.issued_certificates = AccountCertificateReader()
    app.state.achievement_store = AccountAchievementStore(projects_enabled=True)
    app.state.chat_store = PostgresChatStore()
    app.include_router(health_router)
    app.include_router(auth_router)
    app.include_router(ai_chat_router)
    app.include_router(profile_router)
    app.include_router(profile_learning_router)
    app.include_router(achievements_router)
    app.include_router(certification_router)
    app.include_router(chat_history_router)
    app.include_router(settings_router)
    return app


app = create_app()
