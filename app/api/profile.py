"""本人档案只读接口。

本模块只处理会话、HTTP 约束和错误映射；数据库字段映射位于
``app.infrastructure.postgres.profile_reader``，资料用例位于
``app.profile.service``。
"""

from typing import Protocol

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from app.api.auth import AuthRoute, Identity, auth_settings, me
from app.api.certification import ApplicationReader
from app.api.learning_models import ProgressError
from app.infrastructure.postgres.profile_reader import PostgresProfileReader
from app.profile.models import LevelKey, MyProfile, ProfileFields
from app.profile.ports import ProfileReader
from app.profile.service import ProfileService, granted_levels

router = APIRouter(
    prefix="/api/v1/me",
    tags=["profile"],
    route_class=AuthRoute,
    responses={code: {"model": ProgressError} for code in (401, 422, 503)},
)


class ProfileStore(Protocol):
    """兼容旧装配名的资料读取端口。"""

    def read(self, connection, account_id: str) -> ProfileFields: ...


# 旧代码和测试仍从 app.api.profile 导入这个名字；实际实现已移到基础设施层。
AccountProfileStore = PostgresProfileReader


def _profile_service(request: Request) -> ProfileService | None:
    """从应用装配中取得服务；保留旧 ``profile_store`` 的兼容回退。"""

    service = getattr(request.app.state, "profile_service", None)
    if service is not None:
        return service
    reader: ProfileReader | None = getattr(request.app.state, "profile_reader", None)
    if reader is None:
        reader = getattr(request.app.state, "profile_store", None)
    if reader is None:
        return None
    applications: ApplicationReader | None = getattr(request.app.state, "application_reader", None)
    return ProfileService(reader, applications)


@router.get("/profile", operation_id="readMyProfile", response_model=MyProfile)
def read_profile(request: Request, user: Identity = Depends(me)) -> MyProfile:
    """从同一只读快照取得本人资料和认定结果，不接受指定他人查询。"""

    if request.query_params:
        raise HTTPException(422, "个人资料不接受查询参数")
    service = _profile_service(request)
    if service is None:
        raise HTTPException(503, "个人资料暂不可用")
    _, engine, _, _ = auth_settings(request)
    try:
        with engine.begin() as connection:
            connection.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            return service.read(connection, user.id)
    except (SQLAlchemyError, ValidationError, RuntimeError):
        raise HTTPException(503, "个人资料暂不可用") from None


__all__ = [
    "AccountProfileStore",
    "LevelKey",
    "MyProfile",
    "ProfileFields",
    "ProfileReader",
    "ProfileService",
    "ProfileStore",
    "granted_levels",
    "read_profile",
    "router",
]
