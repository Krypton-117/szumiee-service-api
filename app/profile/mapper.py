"""把资料来源模型映射为对外稳定模型。"""

from collections.abc import Iterable

from .models import MyProfile, ProfileFields


_IDENTITY_LABELS = {
    "student": "学员",
    "ta": "助教",
    "department_head": "部长",
    "lecturer": "讲师",
    "department_officer": "干事",
}


def display_identity(active_duty_kinds: Iterable[str] | None = None,
                     roles: Iterable[str] | None = None) -> str:
    """按现有菜单口径生成展示身份，不把它用于授权。

    复合账号优先使用当前有效任命；旧平面账号使用兼容的 ``roles`` 列。
    学员入口始终保留，和现有认证模块的页面入口口径一致。
    """

    if active_duty_kinds is not None:
        normalized = {
            item.strip().casefold()
            for item in active_duty_kinds
            if isinstance(item, str) and item.strip()
        }
    else:
        role_aliases = {
            "student": "student",
            "学员": "student",
            "ta": "ta",
            "助教": "ta",
            "department_head": "department_head",
            "部长": "department_head",
            "mgmt": "mgmt",
        }
        normalized = {
            role_aliases.get(item.strip().casefold(), "")
            for item in (roles or ())
            if isinstance(item, str) and item.strip()
        }

    scopes = ["student"]
    if "ta" in normalized:
        scopes.append("ta")
    if "department_head" in normalized or "mgmt" in normalized:
        scopes.append("department_head")
    return " · ".join(_IDENTITY_LABELS[scope] for scope in scopes)


def to_my_profile(fields: ProfileFields, account_id: str,
                  engineer_levels: list[str] | None) -> MyProfile:
    """合并本人账号标识和等级结果，形成 HTTP 响应。"""

    return MyProfile(
        accountId=account_id,
        **fields.model_dump(),
        engineerLevels=engineer_levels,
    )
