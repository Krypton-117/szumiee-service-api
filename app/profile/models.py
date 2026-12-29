"""个人资料接口的稳定模型。

这些模型是数据库适配器与 HTTP 路由之间的边界。数据库的复合类型、
JSONB 路径和历史字段名不应泄漏到这里。
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


LevelKey = Literal["basic", "mid", "high", "top"]
AffiliationKey = Literal["training_camp", "association"]


class SeatInfo(BaseModel):
    """本人当前座位；没有可靠座位记录时整个字段为 ``null``。"""

    model_config = ConfigDict(extra="forbid")

    campYear: str | None = None
    classroom: str | None = None
    seatNumber: str | None = None


class ProfileFields(BaseModel):
    """资料读取端提供的字段，不包含会话账号标识和等级申请记录。"""

    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    school: str | None = None
    major: str | None = None
    grade: str | None = None
    studentNumber: str | None = None
    department: str | None = None
    identity: str | None = None
    trainingStatus: str | None = None
    engineerLevel: str | None = Field(default=None, exclude=True)
    affiliation: AffiliationKey | None = None
    associationStatus: str | None = None
    campPeriods: list[int] | None = None
    seatInfo: SeatInfo | None = None


class MyProfile(BaseModel):
    """``GET /api/v1/me/profile`` 的响应模型。

    所有字段都出现在响应中；资料依赖没有可靠值时使用 ``null``，而不是
    省略字段。这样前端可以按一个稳定的 JSON 契约渲染空状态。
    """

    model_config = ConfigDict(extra="forbid")

    accountId: str = Field(min_length=1)
    name: str | None
    school: str | None
    major: str | None
    grade: str | None
    studentNumber: str | None
    department: str | None
    identity: str | None
    trainingStatus: str | None
    engineerLevels: list[LevelKey] | None
    affiliation: AffiliationKey | None
    associationStatus: str | None
    campPeriods: list[int] | None
    seatInfo: SeatInfo | None
