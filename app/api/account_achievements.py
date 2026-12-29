"""从真实徽章和项目成员记录读取本人奖章与参与项目。"""

from datetime import datetime, timezone

import sqlalchemy as sa
from sqlalchemy.exc import ProgrammingError

from app.api.achievements import BadgeDetail, MemberProject
from app.core.accounts import BUSINESS_SCHEMA


_SCHEMA_MISMATCH_CODES = {"42P01", "42703", "42883"}


def _from_epoch_ms(value) -> datetime | None:
    """把徽章颁发时间转换为带时区时间；异常值不进入展示协议。"""

    try:
        return datetime.fromtimestamp(int(value) / 1000, tz=timezone.utc) if value is not None else None
    except (TypeError, ValueError, OverflowError, OSError):
        return None


class AccountAchievementStore:
    """按账号读取已颁发奖章和项目成员记录，不从其他账号推断数据。

    ``projects_enabled`` 由个人页面应用装配；旧完整服务没有项目来源时，
    仍保留 ``None`` 的“数据源未接入”语义。
    """

    def __init__(self, projects_enabled: bool = False):
        self.projects_enabled = projects_enabled

    def badges(self, connection, account_id: str) -> list[BadgeDetail]:
        """把每条徽章颁发记录映射为一条奖章明细。"""

        try:
            with connection.begin_nested():
                rows = connection.execute(sa.text(f"""
                    select award.badge_award_id as id, badge.name, meta.reason, award.awarded_at
                    from {BUSINESS_SCHEMA}.badge_award award
                    join {BUSINESS_SCHEMA}.badge badge
                      on badge.badge_id = award.badge_id
                    left join {BUSINESS_SCHEMA}.admin_badge_award_meta meta
                      on meta.badge_award_id = award.badge_award_id
                    where award.owner_id = :account_id
                    order by award.awarded_at, award.badge_award_id
                """), {'account_id': account_id}).mappings().all()
        except ProgrammingError as error:
            if getattr(getattr(error, 'orig', None), 'sqlstate', None) != '42P01':
                raise
            with connection.begin_nested():
                rows = connection.execute(sa.text(f"""
                    select award.badge_award_id as id, badge.name, NULL::text as reason,
                           award.awarded_at
                    from {BUSINESS_SCHEMA}.badge_award award
                    join {BUSINESS_SCHEMA}.badge badge
                      on badge.badge_id = award.badge_id
                    where award.owner_id = :account_id
                    order by award.awarded_at, award.badge_award_id
                """), {'account_id': account_id}).mappings().all()
        return [
            BadgeDetail(
                id=row['id'],
                name=row['name'],
                reason=row['reason'],
                count=1,
                awardedAt=_from_epoch_ms(row.get('awarded_at')),
            )
            for row in rows
        ]

    def projects(self, connection, account_id: str) -> list[MemberProject] | None:
        """读取已接入的项目成员结构；旧库缺表时保留“数据待接入”语义。"""

        if not self.projects_enabled:
            return None
        try:
            with connection.begin_nested():
                rows = connection.execute(sa.text(f"""
                    select project.project_id as id, project.name, project.status,
                           member.role, project.summary, project.started_at, project.completed_at
                    from {BUSINESS_SCHEMA}.project_member member
                    join {BUSINESS_SCHEMA}.achievement_project project
                      on project.project_id = member.project_id
                    where member.account_id = :account_id
                    order by project.started_at desc nulls last, project.project_id
                """), {'account_id': account_id}).mappings().all()
        except ProgrammingError as error:
            if getattr(getattr(error, 'orig', None), 'sqlstate', None) not in _SCHEMA_MISMATCH_CODES:
                raise
            return None

        result: list[MemberProject] = []
        for row in rows:
            status = row.get('status')
            if status not in {'active', 'completed', 'unknown'}:
                status = 'unknown'
            result.append(MemberProject(
                id=row['id'],
                name=row['name'],
                status=status,
                role=row.get('role'),
                summary=row.get('summary'),
                startedAt=row.get('started_at'),
                completedAt=row.get('completed_at'),
            ))
        return result
