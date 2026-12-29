"""PostgreSQL 个人资料读取适配器。

当前云端账号使用 PostgreSQL composite + JSONB 可读投影；本地旧副本仍可能
是平面 ``zg.account``。适配器只在这里处理两种物理结构，向上层统一返回
``ProfileFields``，因此路由和前端契约不随数据库迁移改变。
"""

from collections.abc import Mapping, Sequence
from typing import Any

import sqlalchemy as sa
from sqlalchemy.exc import ProgrammingError

from app.core.accounts import BUSINESS_SCHEMA
from app.profile.mapper import display_identity
from app.profile.models import AffiliationKey, ProfileFields, SeatInfo


_SCHEMA_MISMATCH_CODES = {"42P01", "42703", "42883"}


def _validated_schema(schema: str) -> str:
    """校验运行配置中的 PostgreSQL schema 标识符。"""

    if not schema or any(not (char.isalnum() or char == "_") for char in schema):
        raise ValueError("业务 schema 名称无效")
    return schema


class PostgresProfileReader:
    """读取本人资料，不读取密码、登录名或会话令牌。"""

    def __init__(self, schema: str = BUSINESS_SCHEMA):
        self.schema = _validated_schema(schema)

    def read(self, connection, account_id: str) -> ProfileFields:
        """优先读取嵌套账号；仅在结构不匹配时回退到旧平面账号。"""

        row = self._try_one(connection, self._nested_query(include_classroom=True), account_id)
        if row is None:
            row = self._try_one(connection, self._nested_query(include_classroom=False), account_id)
        if row is None:
            row = self._try_one(connection, self._flat_query(), account_id)
        if row is None:
            raise RuntimeError("账号资料表结构不可用")
        return self._map_row(connection, row)

    def _nested_query(self, include_classroom: bool) -> sa.TextClause:
        classroom = ", to_jsonb(a.classroom) AS classroom" if include_classroom else ""
        # account_id 使用显式限定，避免未来 join 其他资料表时产生歧义。
        return sa.text(f"""
            SELECT a.account_id,
                   to_jsonb(a.personal) AS personal,
                   to_jsonb(a."职务") AS duties
                   {classroom}
            FROM {self._quoted_account()} AS a
            WHERE account_id = :account_id
        """)

    def _flat_query(self) -> sa.TextClause:
        return sa.text(f"""
            SELECT account_id,
                   name,
                   school,
                   major,
                   grade,
                   student_number AS "studentNumber",
                   department,
                   training_status AS "trainingStatus",
                   engineer_level AS "engineerLevel",
                   roles
            FROM {self._quoted_account()}
            WHERE account_id = :account_id
        """)

    def _quoted_account(self) -> str:
        """返回经过校验的业务账号表标识符。"""

        return f'"{self.schema}"."account"'

    def _try_one(self, connection, query: sa.TextClause, account_id: str):
        """在保存点内尝试一套物理查询，结构不匹配时让上层选择回退。"""

        try:
            with connection.begin_nested():
                return connection.execute(query, {"account_id": account_id}).mappings().one()
        except ProgrammingError as error:
            sqlstate = getattr(getattr(error, "orig", None), "sqlstate", None)
            if sqlstate in _SCHEMA_MISMATCH_CODES:
                return None
            raise

    def _map_row(self, connection, row: Mapping[str, Any]) -> ProfileFields:
        personal = _as_mapping(row.get("personal"))
        duties = _as_mapping(row.get("duties"))
        classroom = _as_mapping(row.get("classroom"))
        extension = _profile_extension(connection, self.schema, row.get("account_id"))

        active_duty_kinds = _duty_kinds(row.get("active_duty_kinds"), duties)
        roles = _text_sequence(row.get("roles"))
        name = _text_or_none(personal.get("name", row.get("name")))
        department = _first_text(
            duties.get("department"),
            personal.get("department"),
            row.get("department"),
        )

        return ProfileFields(
            name=name,
            school=_text_or_none(personal.get("school", row.get("school"))),
            major=_text_or_none(personal.get("major", row.get("major"))),
            grade=_text_or_none(personal.get("grade", row.get("grade"))),
            studentNumber=_text_or_none(
                personal.get("student_number", personal.get("studentNumber", row.get("studentNumber")))
            ),
            department=department,
            identity=_first_text(
                extension.get("identity_label"),
                personal.get("identity_label"),
                row.get("identityLabel"),
            ) or display_identity(active_duty_kinds if active_duty_kinds is not None else None, roles),
            trainingStatus=_normalize_training_status(
                personal.get("training_status", personal.get("trainingStatus", row.get("trainingStatus")))
            ),
            engineerLevel=_first_text(
                personal.get("engineer_level"),
                personal.get("engineerLevel"),
                row.get("engineerLevel"),
            ),
            # 归属只接受显式数据库来源，不根据用户名、角色或培训状态推断。
            affiliation=_affiliation(personal, duties, row, extension),
            associationStatus=_first_text(
                personal.get("association_status"),
                personal.get("associationStatus"),
                duties.get("association_status"),
                duties.get("associationStatus"),
                row.get("association_status"),
                row.get("associationStatus"),
                extension.get("association_status"),
            ),
            campPeriods=_camp_periods(
                personal.get("camp_periods", personal.get("campPeriods",
                duties.get("camp_periods", duties.get("campPeriods",
                row.get("camp_periods", row.get("campPeriods", extension.get("camp_periods")))))))
            ),
            seatInfo=_seat_info(connection, self.schema, classroom, extension),
        )


def _profile_extension(connection, schema: str, account_id: Any) -> Mapping[str, Any]:
    """读取可选的平面扩展表；旧库没有这张表时保持兼容。"""

    if not isinstance(account_id, str) or not account_id:
        return {}
    try:
        with connection.begin_nested():
            row = connection.execute(
                sa.text(
                    f'''SELECT affiliation, association_status, camp_periods, identity_label, camp_year, classroom, seat_number
                        FROM "{schema}"."account_profile_extension"
                        WHERE account_id = :account_id'''
                ),
                {"account_id": account_id},
            ).mappings().one_or_none()
    except ProgrammingError as error:
        sqlstate = getattr(getattr(error, "orig", None), "sqlstate", None)
        if sqlstate in _SCHEMA_MISMATCH_CODES:
            return {}
        raise
    return dict(row) if row is not None else {}


def _as_mapping(value: Any) -> dict[str, Any]:
    return dict(value) if isinstance(value, Mapping) else {}


def _text_or_none(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    value = value.strip()
    return value or None


def _first_text(*values: Any) -> str | None:
    for value in values:
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _text_sequence(value: Any) -> tuple[str, ...]:
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        return ()
    return tuple(item for item in value if isinstance(item, str))


def _duty_kinds(raw: Any, duties: Mapping[str, Any]) -> tuple[str, ...] | None:
    if raw is not None:
        return _text_sequence(raw)
    active = duties.get("active")
    if not isinstance(active, Sequence) or isinstance(active, (str, bytes)):
        return None
    result = []
    for item in active:
        if isinstance(item, Mapping):
            value = item.get("kind")
        else:
            value = item
        if isinstance(value, str):
            result.append(value)
    return tuple(result)


def _affiliation(*sources: Mapping[str, Any]) -> AffiliationKey | None:
    allowed = {"training_camp", "association"}
    for source in sources:
        value = source.get("affiliation")
        if value in allowed:
            return value
    return None


def _camp_periods(value: Any) -> list[int] | None:
    if value is None:
        return None
    if not isinstance(value, list):
        return None
    if any(isinstance(item, bool) or not isinstance(item, int) for item in value):
        return None
    return sorted(set(value))


def _normalize_training_status(value: Any) -> str | None:
    """把历史状态归一到资料页约定的二元展示值。"""

    text = _text_or_none(value)
    if text is None:
        return None
    normalized = text.casefold().replace(" ", "")
    if normalized in {"在训中", "训练中", "在训", "active", "training", "暑期训练营学员", "学员"}:
        return "在训中"
    if normalized in {"未在训", "已结束", "inactive", "ended", "毕业", "退出", "未参加"}:
        return "未在训"
    return None


def _camp_year_text(value: Any) -> str | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int) and 1900 <= value <= 2200:
        return f"{value}年暑期训练营"
    if isinstance(value, str) and value.strip():
        text = value.strip()
        return text if "训练营" in text else f"{text}年暑期训练营"
    return None


def _seat_info(
    connection, schema: str, classroom: Mapping[str, Any], extension: Mapping[str, Any] | None = None
) -> SeatInfo | None:
    """优先读取平面扩展字段，兼容云端嵌套 classroom 投影。"""

    extension = extension or {}
    extension_classroom = _first_text(extension.get("classroom"))
    extension_seat = _first_text(extension.get("seat_number"), extension.get("seatNumber"))
    extension_camp_year = _camp_year_text(extension.get("camp_year", extension.get("campYear")))
    if extension_classroom or extension_seat or extension_camp_year:
        return SeatInfo(
            campYear=extension_camp_year,
            classroom=extension_classroom,
            seatNumber=extension_seat,
        )

    if not classroom:
        return None
    classroom_id = _first_text(classroom.get("classroom_id"), classroom.get("classroomId"))
    seat_id = _first_text(classroom.get("seat_id"), classroom.get("seatId"))
    if not classroom_id and not seat_id:
        return None

    classroom_name = _first_text(classroom.get("name"), classroom.get("classroom"), classroom_id)
    if classroom_id:
        try:
            with connection.begin_nested():
                name = connection.execute(
                    sa.text(
                        f'SELECT name FROM "{schema}"."classroom" '
                        "WHERE classroom_id = :classroom_id"
                    ),
                    {"classroom_id": classroom_id},
                ).scalar_one_or_none()
            if isinstance(name, str) and name:
                classroom_name = name
        except ProgrammingError as error:
            sqlstate = getattr(getattr(error, "orig", None), "sqlstate", None)
            if sqlstate not in _SCHEMA_MISMATCH_CODES:
                raise

    return SeatInfo(
        campYear=_camp_year_text(classroom.get("camp_year", classroom.get("campYear"))),
        classroom=classroom_name,
        seatNumber=seat_id,
    )
