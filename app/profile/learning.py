"""旧版平面业务库的只读学习进度适配器。

当前本地 PostgreSQL 副本仍使用 ``zg.account`` 平面字段和
``zg.enrollment`` 选课表，尚未迁移到云端的复合账号/派生学习结构。
资料页只需要课程名称，因此这里提供同一公开 ``Progress`` 契约的最小
读取实现，不把旧表结构泄漏到前端，也不启用学习写接口。
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from fractions import Fraction
from math import floor
from typing import Any

import sqlalchemy as sa
from sqlalchemy.exc import ProgrammingError

from app.api.learning_models import Progress


_SCHEMA_MISMATCH_CODES = {"42P01", "42703", "42883"}
LEVELS = (("basic", "初阶"), ("mid", "中阶"), ("high", "高阶"), ("top", "卓越"))
LEVEL_ALIASES = {
    "初阶": "basic",
    "basic": "basic",
    "中阶": "mid",
    "mid": "mid",
    "高阶": "high",
    "high": "high",
    "卓越": "top",
    "top": "top",
}


def _round_half_up(value: Fraction) -> int:
    return floor(value + Fraction(1, 2))


def _validated_schema(schema: str) -> str:
    if not schema or any(not (char.isalnum() or char == "_") for char in schema):
        raise ValueError("业务 schema 名称无效")
    return schema


class LegacyLearningProgressReader:
    """把平面 ``zg`` 选课数据转换为前端已有的学习进度契约。"""

    def __init__(self, schema: str = "zg"):
        self.schema = _validated_schema(schema)

    def read(self, connection, account_id: str) -> Progress:
        courses = connection.execute(
            sa.text(f"""
                SELECT c.course_id, c.name, c.level, e.completed, e.finished_at
                FROM "{self.schema}"."course" AS c
                JOIN "{self.schema}"."enrollment" AS e ON e.course_id = c.course_id
                WHERE e.account_id = :account_id
                ORDER BY c.name, c.course_id
            """),
            {"account_id": account_id},
        ).mappings().all()

        grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for course in courses:
            item = self._course(connection, account_id, course)
            key = LEVEL_ALIASES.get(str(course["level"]), "basic")
            grouped[key].append(item)

        levels = []
        for key, name in LEVELS:
            items = grouped[key]
            percent = _round_half_up(
                sum((Fraction(item["progressPercent"]) for item in items), Fraction()) / len(items)
            ) if items else 0
            levels.append({
                "id": key,
                "name": name,
                "locked": False,
                "progressPercent": percent,
                "courses": items,
            })
        return Progress.model_validate({"draftScope": account_id, "levels": levels})

    def _course(self, connection, account_id: str, course: Mapping[str, Any]) -> dict[str, Any]:
        chapters = connection.execute(
            sa.text(f"""
                SELECT chapter_id, name, pos
                FROM "{self.schema}"."chapter"
                WHERE course_id = :course_id
                ORDER BY pos
            """),
            {"course_id": course["course_id"]},
        ).mappings().all()

        chapter_items = [
            self._chapter(connection, account_id, course["course_id"], chapter)
            for chapter in chapters
        ]
        course_percent = _round_half_up(
            sum((Fraction(item["completedRequiredTasks"] * 100, item["totalRequiredTasks"])
                 for item in chapter_items if item["totalRequiredTasks"]), Fraction())
            / sum(1 for item in chapter_items if item["totalRequiredTasks"])
        ) if any(item["totalRequiredTasks"] for item in chapter_items) else 0

        return {
            "id": str(course["course_id"]),
            "name": str(course["name"]),
            "level": str(course["level"]),
            "teacher": "",
            "ta": "",
            "resources": [],
            "requiredTasksLocked": None,
            "courseCompleted": bool(course["completed"]),
            "courseFinishedAt": course["finished_at"],
            "homework": None,
            "progressPercent": course_percent,
            "chapters": chapter_items,
        }

    def _chapter(self, connection, account_id: str, course_id: str, chapter: Mapping[str, Any]) -> dict[str, Any]:
        tasks = connection.execute(
            sa.text(f"""
                SELECT task_id, name, COALESCE(description, '') AS description,
                       counts_toward_progress
                FROM "{self.schema}"."task"
                WHERE course_id = :course_id AND chapter_id = :chapter_id
                ORDER BY pos
            """),
            {"course_id": course_id, "chapter_id": chapter["chapter_id"]},
        ).mappings().all()
        done = self._done_tasks(connection, account_id, course_id, chapter["chapter_id"])
        task_items = [
            {
                "id": str(task["task_id"]),
                "name": str(task["name"]),
                "description": str(task["description"] or ""),
                "requirement": "required" if task["counts_toward_progress"] else "optional",
                "done": str(task["task_id"]) in done,
            }
            for task in tasks
        ]
        required = [task for task in task_items if task["requirement"] == "required"]
        completed_required = sum(task["done"] for task in required)
        total = len(task_items)
        done_count = sum(task["done"] for task in task_items)
        return {
            "id": str(chapter["chapter_id"]),
            "name": str(chapter["name"]),
            "version": 0,
            "sections": [{
                "id": str(chapter["chapter_id"]),
                "name": str(chapter["name"]),
                "topic": "",
                "tasks": task_items,
            }],
            "completedTasks": done_count,
            "totalTasks": total,
            "completedRequiredTasks": completed_required,
            "totalRequiredTasks": len(required),
            "completed": total > 0 and done_count == total,
            "progressPercent": _round_half_up(Fraction(completed_required * 100, len(required))) if required else 0,
        }

    def _done_tasks(self, connection, account_id: str, course_id: str, chapter_id: str) -> set[str]:
        """读取可选的进度表；旧库没有该表时按未完成返回。"""

        try:
            with connection.begin_nested():
                rows = connection.execute(
                    sa.text(f"""
                        SELECT task_id
                        FROM "{self.schema}"."task_progress"
                        WHERE account_id = :account_id AND course_id = :course_id
                          AND chapter_id = :chapter_id AND done
                    """),
                    {"account_id": account_id, "course_id": course_id, "chapter_id": chapter_id},
                ).scalars().all()
        except ProgrammingError as error:
            if getattr(getattr(error, "orig", None), "sqlstate", None) not in _SCHEMA_MISMATCH_CODES:
                raise
            return set()
        return {str(item) for item in rows}
