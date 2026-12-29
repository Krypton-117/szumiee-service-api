"""个人资料用例服务。"""

from typing import get_args

from app.api.certification import ApplicationReader, CurrentApplication

from .mapper import to_my_profile
from .models import LevelKey, MyProfile


_LEGACY_LEVELS: dict[str, LevelKey] = {
    "basic": "basic",
    "mid": "mid",
    "high": "high",
    "top": "top",
    "初级工程师": "basic",
    "中级工程师": "mid",
    "高级工程师": "high",
    "卓越工程师": "top",
}


def legacy_level(value: str | None) -> list[LevelKey]:
    """将旧账号表中的工程师等级映射到现有资料页枚举。"""

    if not isinstance(value, str):
        return []
    level = _LEGACY_LEVELS.get(value.strip())
    return [level] if level is not None else []
from .ports import ProfileReader


def granted_levels(records: list[CurrentApplication]) -> list[LevelKey] | None:
    """按认定顺序返回已生效等级；不确定记录不伪装成空数组。"""

    if any(record.level is None for record in records):
        return None
    statuses = {record.level: record.status for record in records}
    if len(statuses) != len(records) or "unknown" in statuses.values():
        return None
    return [level for level in get_args(LevelKey) if statuses.get(level) == "granted"]


class ProfileService:
    """协调资料读取和工程师等级读取，不持有数据库连接。"""

    def __init__(self, reader: ProfileReader, application_reader: ApplicationReader | None = None):
        self.reader = reader
        self.application_reader = application_reader

    def read(self, connection, account_id: str) -> MyProfile:
        """在同一只读快照中读取资料与等级。"""

        fields = self.reader.read(connection, account_id)
        if self.application_reader is None:
            levels = None
        else:
            records = self.application_reader.current(connection, account_id)
            # 新认证记录优先；没有记录时兼容旧版 account.engineer_level。
            levels = granted_levels(records) if records else legacy_level(fields.engineerLevel)
        return to_my_profile(fields, account_id, levels)
