"""个人资料页依赖的只读学习进度接口。"""

import os

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.exc import SQLAlchemyError

from app.api.auth import AuthRoute, Identity, auth_settings, me
from app.api.learning_models import Progress, ProgressError
from app.profile.learning import LegacyLearningProgressReader

router = APIRouter(
    prefix="/api/v1/me/learning-progress",
    tags=["learning-progress"],
    route_class=AuthRoute,
    responses={401: {"model": ProgressError}, 503: {"model": ProgressError}},
)


@router.get("", operation_id="readProgress", response_model=Progress)
def read_profile_learning(request: Request, user: Identity = Depends(me)) -> Progress:
    """从本地旧版选课表读取当前账号的课程名称和只读进度。"""

    _, engine, _, _ = auth_settings(request)
    if engine is None:
        raise HTTPException(503, "学习进度暂不可用")
    schema = os.environ.get("BUSINESS_SCHEMA", "zg")
    try:
        with engine.connect() as connection:
            return LegacyLearningProgressReader(schema).read(connection, user.id)
    except (SQLAlchemyError, ValueError):
        raise HTTPException(503, "学习进度暂不可用") from None
