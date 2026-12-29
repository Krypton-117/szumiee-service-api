"""为本地个人页面联调写入一半账号的可重复演示数据。

数据范围只覆盖本脚本拥有的 ``demo-profile-page-*`` 记录以及明确列出的 15 个
本地演示账号，不连接远程数据库，也不写入真实 API Key 或伪造文件对象。

需要通过 ``DATABASE_URL`` 或 ``MIGRATION_DATABASE_URL`` 提供目标 PostgreSQL
连接地址后运行：

    python -m scripts.seed_profile_demo_pages
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
import re
import secrets
from typing import Any

import sqlalchemy as sa

from app.core.database import database_engine
from app.core.security import password_hasher


SCHEMA = os.environ.get("BUSINESS_SCHEMA", "zg")
PREFIX = "demo-profile-page-"
ROUTE_ID = "demo-summer-route-2025"
COURSE_ID = "demo-c-course-2025"
CHAPTER_ID = f"{COURSE_ID}-ch1"
TASK_ID = f"{COURSE_ID}-task1"
ADMIN_ID = f"{PREFIX}operator"

# 15/30 个本地账号，按学员、助教、部长分层抽取，保留林诗栋作为首个联调账号。
SELECTED_ACCOUNT_IDS = (
    "demo-linshidong-2025",
    "synthetic-student-02",
    "synthetic-student-03",
    "synthetic-student-04",
    "synthetic-student-05",
    "synthetic-student-06",
    "synthetic-student-07",
    "synthetic-student-08",
    "synthetic-student-11",
    "synthetic-student-12",
    "synthetic-student-13",
    "synthetic-student-14",
    "synthetic-student-21",
    "synthetic-student-22",
    "synthetic-student-23",
)

# 仅给部分账号写入通过/处理中/退回等真实状态的演示记录，避免所有账号同质化。
CERTIFICATION_CASES: tuple[dict[str, Any], ...] = (
    {"account_id": "synthetic-student-02", "level": "初阶", "status": "passed", "offset": 1},
    {"account_id": "synthetic-student-03", "level": "中阶", "status": "submitted", "offset": 2},
    {"account_id": "synthetic-student-04", "level": "高阶", "status": "minister_approved", "offset": 3},
    {"account_id": "synthetic-student-05", "level": "卓越", "status": "passed", "offset": 4},
    {"account_id": "synthetic-student-06", "level": "初阶", "status": "rejected", "offset": 5},
    {"account_id": "synthetic-student-11", "level": "初阶", "status": "passed", "offset": 6},
    {"account_id": "synthetic-student-21", "level": "中阶", "status": "processing", "offset": 7},
    {"account_id": "synthetic-student-22", "level": "初阶", "status": "passed", "offset": 8},
)

PROJECTS: tuple[dict[str, Any], ...] = (
    {
        "id": f"{PREFIX}project-course-practice",
        "name": "C语言课程实践作业",
        "summary": "围绕 C 语言程序设计课程完成必做任务、大作业材料准备与演示汇报，形成可复核的学习记录。",
        "status": "completed",
        "started_at": datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc),
        "completed_at": datetime(2026, 12, 18, 17, 30, tzinfo=timezone.utc),
    },
    {
        "id": f"{PREFIX}project-platform-integration",
        "name": "卓工平台培养流程联调",
        "summary": "联调成员、学习路线、课程任务、学习记录、材料审核和工程师等级认定等培养链路。",
        "status": "active",
        "started_at": datetime(2026, 12, 8, 9, 0, tzinfo=timezone.utc),
        "completed_at": None,
    },
    {
        "id": f"{PREFIX}project-camp-records",
        "name": "暑期训练营学习记录整理",
        "summary": "整理训练营课程进度、学员参与情况和汇报准备信息，保留后续审核与认定所需的记录。",
        "status": "completed",
        "started_at": datetime(2026, 11, 24, 9, 0, tzinfo=timezone.utc),
        "completed_at": datetime(2026, 12, 12, 17, 30, tzinfo=timezone.utc),
    },
)

# 项目成员角色与实际角色分开保存，便于验证同一成员在不同项目中的职责。
PROJECT_MEMBER_ROWS: tuple[tuple[str, str, str], ...] = (
    ("course-practice", "demo-linshidong-2025", "课程实践成员"),
    ("course-practice", "synthetic-student-02", "课程实践成员"),
    ("course-practice", "synthetic-student-03", "课程实践成员"),
    ("course-practice", "synthetic-student-04", "课程实践成员"),
    ("course-practice", "synthetic-student-05", "课程实践成员"),
    ("course-practice", "synthetic-student-06", "课程实践成员"),
    ("course-practice", "synthetic-student-11", "课程助教"),
    ("course-practice", "synthetic-student-12", "课程助教"),
    ("platform-integration", "demo-linshidong-2025", "学员代表"),
    ("platform-integration", "synthetic-student-02", "课程协作"),
    ("platform-integration", "synthetic-student-03", "课程协作"),
    ("platform-integration", "synthetic-student-04", "材料审核协作"),
    ("platform-integration", "synthetic-student-05", "材料审核协作"),
    ("platform-integration", "synthetic-student-07", "学员代表"),
    ("platform-integration", "synthetic-student-08", "课程协作"),
    ("platform-integration", "synthetic-student-13", "课程助教"),
    ("platform-integration", "synthetic-student-14", "课程助教"),
    ("platform-integration", "synthetic-student-21", "项目协调"),
    ("platform-integration", "synthetic-student-22", "项目协调"),
    ("platform-integration", "synthetic-student-23", "项目协调"),
    ("camp-records", "demo-linshidong-2025", "训练营学员"),
    ("camp-records", "synthetic-student-06", "训练营学员"),
    ("camp-records", "synthetic-student-07", "训练营学员"),
    ("camp-records", "synthetic-student-08", "训练营学员"),
    ("camp-records", "synthetic-student-13", "课程助教"),
    ("camp-records", "synthetic-student-14", "课程助教"),
    ("camp-records", "synthetic-student-21", "部门协调"),
    ("camp-records", "synthetic-student-23", "部门协调"),
)

BADGES: tuple[dict[str, str], ...] = (
    {
        "id": f"{PREFIX}badge-learning-star",
        "name": "学习之星",
        "type": "study",
        "image_url": "/assets/badges/learning-star.svg",
        "intro": "持续完成课程任务并保持稳定学习记录。",
    },
    {
        "id": f"{PREFIX}badge-practice",
        "name": "实践达人",
        "type": "project",
        "image_url": "/assets/badges/practice.svg",
        "intro": "在工程实践、大作业准备或汇报中完成了可复核的实践成果。",
    },
    {
        "id": f"{PREFIX}badge-collaboration",
        "name": "协作伙伴",
        "type": "activity",
        "image_url": "/assets/badges/collaboration.svg",
        "intro": "在课程协作、材料整理或训练营组织中积极承担协作职责。",
    },
)

BADGE_AWARDS: tuple[tuple[str, str, str], ...] = (
    ("learning-star", "demo-linshidong-2025", "完成 C 语言程序设计首个阶段任务。"),
    ("learning-star", "synthetic-student-02", "课程任务完成并提交学习记录。"),
    ("learning-star", "synthetic-student-03", "连续保持课程进度更新。"),
    ("learning-star", "synthetic-student-04", "完成高阶学习记录整理。"),
    ("learning-star", "synthetic-student-05", "完成卓越阶段学习材料准备。"),
    ("learning-star", "synthetic-student-11", "助教身份下持续完成个人学习任务。"),
    ("practice", "synthetic-student-02", "完成课程实践作业并参与演示准备。"),
    ("practice", "synthetic-student-04", "参与平台培养流程联调。"),
    ("practice", "synthetic-student-05", "参与暑期训练营实践整理。"),
    ("practice", "synthetic-student-21", "承担项目协调和实践推进工作。"),
    ("collaboration", "synthetic-student-06", "协助整理训练营学习记录。"),
    ("collaboration", "synthetic-student-07", "参与跨角色课程协作。"),
    ("collaboration", "synthetic-student-08", "协助准备材料审核信息。"),
    ("collaboration", "synthetic-student-13", "完成助教协作任务。"),
    ("collaboration", "synthetic-student-23", "协助部门协调与项目沟通。"),
)

CHAT_TEXT: tuple[tuple[str, str], ...] = (
    ("如何安排 C 语言程序设计的学习？", "建议先完成变量与数据类型章节的必做任务，再整理课程实践作业材料；正式认定仍以平台记录和审核结果为准。"),
    ("工程师等级申请需要准备什么？", "请先核对当前等级的课程完成情况，再按平台要求准备大作业材料。提交后会依次进入部长初审和后台终审。"),
    ("暑期训练营的学习记录在哪里查看？", "可以在学习进度页查看课程和章节进度，历史对话仅保存与智能助手的交流摘要，不替代正式学习记录。"),
)


def _schema_name() -> str:
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", SCHEMA):
        raise SystemExit("BUSINESS_SCHEMA 只能包含标准 SQL 标识符字符")
    return SCHEMA


def _connection_url() -> str:
    value = os.environ.get("MIGRATION_DATABASE_URL") or os.environ.get("DATABASE_URL")
    if not value:
        raise SystemExit("请设置 MIGRATION_DATABASE_URL 或 DATABASE_URL")
    return value


def _epoch_ms(value: datetime) -> int:
    return int(value.timestamp() * 1000)


def _project_id(short_name: str) -> str:
    return f"{PREFIX}project-{short_name}"


def _fetch_selected(connection, schema: str) -> dict[str, dict[str, Any]]:
    statement = sa.text(
        f'SELECT account_id, username, name, roles FROM "{schema}"."account" '
        "WHERE account_id IN :ids"
    ).bindparams(sa.bindparam("ids", expanding=True))
    rows = connection.execute(statement, {"ids": list(SELECTED_ACCOUNT_IDS)}).mappings().all()
    selected = {str(row["account_id"]): dict(row) for row in rows}
    missing = [account_id for account_id in SELECTED_ACCOUNT_IDS if account_id not in selected]
    if missing:
        raise SystemExit(f"目标本地账号不存在，未写入任何数据：{', '.join(missing)}")
    return selected


def _cleanup_owned_rows(connection, schema: str) -> None:
    # 先删子表，再删拥有者，避免外键影响其他账号或既有业务记录。
    connection.execute(sa.text(f'DELETE FROM "{schema}"."chat_message" WHERE message_id LIKE :prefix'), {"prefix": f"{PREFIX}%"})
    connection.execute(sa.text(f'DELETE FROM "{schema}"."chat_session" WHERE id LIKE :prefix'), {"prefix": f"{PREFIX}%"})
    connection.execute(sa.text(f'DELETE FROM "{schema}"."certification_application_material" WHERE certification_id LIKE :prefix'), {"prefix": f"{PREFIX}%"})
    connection.execute(sa.text(f'DELETE FROM "{schema}"."certification" WHERE certification_id LIKE :prefix'), {"prefix": f"{PREFIX}%"})
    connection.execute(sa.text(f'DELETE FROM "{schema}"."badge_award" WHERE badge_award_id LIKE :prefix'), {"prefix": f"{PREFIX}%"})
    connection.execute(sa.text(f'DELETE FROM "{schema}"."badge" WHERE badge_id LIKE :prefix'), {"prefix": f"{PREFIX}%"})
    connection.execute(sa.text(f'DELETE FROM "{schema}"."project_member" WHERE project_id LIKE :prefix'), {"prefix": f"{PREFIX}%"})
    connection.execute(sa.text(f'DELETE FROM "{schema}"."achievement_project" WHERE project_id LIKE :prefix'), {"prefix": f"{PREFIX}%"})
    connection.execute(sa.text(f'DELETE FROM "{schema}"."admin_account" WHERE admin_account_id = :admin_id'), {"admin_id": ADMIN_ID})


def _ensure_operator(connection, schema: str) -> None:
    # 徽章和证书记录要求有操作人外键；密码随机生成且不输出，不作为可登录演示账号。
    operator_hash = password_hasher.hash(secrets.token_urlsafe(32))
    connection.execute(sa.text(f"""
        INSERT INTO "{schema}"."admin_account"
            (admin_account_id, name, account, password_hash, role)
        VALUES (:id, '演示数据管理员', :account, :password_hash, 'admin')
    """), {"id": ADMIN_ID, "account": f"{PREFIX}operator", "password_hash": operator_hash})


def _write_route_release(connection, schema: str) -> None:
    snapshot = {
        "name": "暑期训练营学习路线（演示发布版）",
        "stages": [
            {
                "name": "初阶",
                "courses": [{"course_id": COURSE_ID, "name": "C语言程序设计"}],
                "guide": {
                    "requirements": [
                        "完成 C 语言程序设计课程必做任务",
                        "提交课程实践材料并完成汇报准备",
                    ],
                    "source": "卓工平台立项文档 V1.0.1（本地联调演示口径）",
                    "metrics": [
                        {"name": "课程任务", "description": "必做任务完成并保留学习记录"},
                        {"name": "实践材料", "description": "课程实践材料可被助教核对"},
                    ],
                    "provisional": True,
                },
            },
            {"name": "中阶", "courses": []},
            {"name": "高阶", "courses": []},
            {"name": "卓越", "courses": []},
        ],
    }
    connection.execute(sa.text(f"""
        INSERT INTO "{schema}"."learning_route_release"
            (route_id, published_updated_at, snapshot)
        VALUES (:route_id, :published_updated_at, CAST(:snapshot AS jsonb))
        ON CONFLICT (route_id) DO UPDATE SET
            published_updated_at = EXCLUDED.published_updated_at,
            snapshot = EXCLUDED.snapshot
    """), {
        "route_id": ROUTE_ID,
        "published_updated_at": datetime(2026, 12, 25, 8, 0, tzinfo=timezone.utc),
        "snapshot": json.dumps(snapshot, ensure_ascii=False),
    })


def _write_projects(connection, schema: str) -> None:
    for project in PROJECTS:
        connection.execute(sa.text(f"""
            INSERT INTO "{schema}"."achievement_project"
                (project_id, name, summary, status, started_at, completed_at, created_at)
            VALUES (:project_id, :name, :summary, :status, :started_at, :completed_at, :created_at)
        """), {
            "project_id": project["id"], "name": project["name"], "summary": project["summary"],
            "status": project["status"], "started_at": project["started_at"],
            "completed_at": project["completed_at"], "created_at": project["started_at"],
        })

    project_map = {
        "course-practice": _project_id("course-practice"),
        "platform-integration": _project_id("platform-integration"),
        "camp-records": _project_id("camp-records"),
    }
    for short_name, account_id, role in PROJECT_MEMBER_ROWS:
        connection.execute(sa.text(f"""
            INSERT INTO "{schema}"."project_member" (project_id, account_id, role)
            VALUES (:project_id, :account_id, :role)
        """), {"project_id": project_map[short_name], "account_id": account_id, "role": role})


def _write_badges(connection, schema: str) -> None:
    for badge in BADGES:
        connection.execute(sa.text(f"""
            INSERT INTO "{schema}"."badge" (badge_id, name, type, image_url, intro)
            VALUES (:badge_id, :name, :type, :image_url, :intro)
        """), {"badge_id": badge["id"], "name": badge["name"], "type": badge["type"],
                 "image_url": badge["image_url"], "intro": badge["intro"]})

    badge_map = {
        "learning-star": f"{PREFIX}badge-learning-star",
        "practice": f"{PREFIX}badge-practice",
        "collaboration": f"{PREFIX}badge-collaboration",
    }
    for index, (badge_key, account_id, reason) in enumerate(BADGE_AWARDS, start=1):
        awarded_at = datetime(2026, 12, 10 + (index % 10), 9 + (index % 8), 0, tzinfo=timezone.utc)
        award_id = f"{PREFIX}award-{index:02d}"
        connection.execute(sa.text(f"""
            INSERT INTO "{schema}"."badge_award"
                (badge_award_id, badge_id, owner_id, awarded_at, operator_id)
            VALUES (:award_id, :badge_id, :owner_id, :awarded_at, :operator_id)
        """), {"award_id": award_id, "badge_id": badge_map[badge_key], "owner_id": account_id,
                 "awarded_at": _epoch_ms(awarded_at), "operator_id": ADMIN_ID})
        connection.execute(sa.text(f"""
            INSERT INTO "{schema}"."admin_badge_award_meta" (badge_award_id, reason)
            VALUES (:award_id, :reason)
        """), {"award_id": award_id, "reason": reason})


def _write_certifications(connection, schema: str) -> None:
    minister_id = f"{PREFIX}minister"
    for index, case in enumerate(CERTIFICATION_CASES, start=1):
        submitted = datetime(2026, 12, 12 + case["offset"], 10, 0, tzinfo=timezone.utc)
        certification_id = f"{PREFIX}cert-{index:02d}"
        status = case["status"]
        params: dict[str, Any] = {
            "certification_id": certification_id,
            "student_id": case["account_id"],
            "level": case["level"],
            "submitted_at": _epoch_ms(submitted),
            "minister_id": None,
            "minister_name": None,
            "minister_at": None,
            "admin_id": None,
            "admin_name": None,
            "admin_at": None,
            "cert_url": None,
            "status": status,
            "reject_reason": None,
            "rejected_by": None,
            "rejected_at": None,
            "granted_at": None,
        }
        if status in {"minister_approved", "processing", "passed"}:
            params.update(
                minister_id=minister_id,
                minister_name="培训部部长（演示）",
                minister_at=_epoch_ms(submitted.replace(hour=15)),
            )
        if status == "processing":
            params.update(admin_id=None, admin_name=None, admin_at=None)
        if status == "passed":
            granted = submitted.replace(day=min(submitted.day + 2, 28), hour=16)
            params.update(
                admin_id=ADMIN_ID,
                admin_name="后台管理员（演示）",
                admin_at=_epoch_ms(granted),
                cert_url=f"oss://demo-profile-pages/certificates/{certification_id}.pdf",
                granted_at=granted,
            )
        if status == "rejected":
            rejected = submitted.replace(day=min(submitted.day + 3, 28), hour=11)
            params.update(
                reject_reason="课程实践材料仍需补充，请完成核对后重新提交。",
                rejected_by=minister_id,
                rejected_at=_epoch_ms(rejected),
            )
        connection.execute(sa.text(f"""
            INSERT INTO "{schema}"."certification" (
                certification_id, student_id, level, submitted_at, minister_id, minister_name,
                minister_at, admin_id, admin_name, admin_at, cert_url, status,
                reject_reason, rejected_by, rejected_at, granted_at
            ) VALUES (
                :certification_id, :student_id, :level, :submitted_at, :minister_id, :minister_name,
                :minister_at, :admin_id, :admin_name, :admin_at, :cert_url, :status,
                :reject_reason, :rejected_by, :rejected_at, :granted_at
            )
        """), params)
        connection.execute(sa.text(f"""
            INSERT INTO "{schema}"."certification_application_material"
                (certification_id, student_id, course_id, submission_id)
            VALUES (:certification_id, :student_id, :course_id, NULL)
        """), {"certification_id": certification_id, "student_id": case["account_id"], "course_id": COURSE_ID})


def _write_progress(connection, schema: str) -> None:
    # 通过的初阶演示记录与现有课程完成位保持一致；林诗栋保留原本的未完成空状态。
    completed_accounts = {
        "synthetic-student-02",
        "synthetic-student-05",
        "synthetic-student-11",
        "synthetic-student-22",
    }
    for account_id in completed_accounts:
        finished_at = datetime(2026, 12, 20, 16, 0, tzinfo=timezone.utc)
        connection.execute(sa.text(f"""
            UPDATE "{schema}"."enrollment"
               SET completed = true, finished_at = :finished_at
             WHERE account_id = :account_id AND course_id = :course_id
        """), {"account_id": account_id, "course_id": COURSE_ID, "finished_at": finished_at})
        connection.execute(sa.text(f"""
            INSERT INTO "{schema}"."task_progress"
                (account_id, course_id, chapter_id, task_id, done, updated_at)
            VALUES (:account_id, :course_id, :chapter_id, :task_id, true, :updated_at)
            ON CONFLICT (account_id, course_id, chapter_id, task_id) DO UPDATE SET
                done = true, updated_at = EXCLUDED.updated_at
        """), {"account_id": account_id, "course_id": COURSE_ID, "chapter_id": CHAPTER_ID,
                 "task_id": TASK_ID, "updated_at": finished_at})
        connection.execute(sa.text(f"""
            INSERT INTO "{schema}"."chapter_completion" (account_id, course_id, chapter_id, completed)
            VALUES (:account_id, :course_id, :chapter_id, true)
            ON CONFLICT (account_id, course_id, chapter_id) DO UPDATE SET completed = true
        """), {"account_id": account_id, "course_id": COURSE_ID, "chapter_id": CHAPTER_ID})


def _write_association_profile_if_empty(connection, schema: str) -> None:
    row = connection.execute(sa.text(f"""
        SELECT name, summary, description, contact
          FROM "{schema}"."association_profile"
         WHERE profile_id = 'default'
    """)).mappings().one_or_none()
    if row is not None and any(isinstance(row[key], str) and row[key].strip() for key in row):
        return
    connection.execute(sa.text(f"""
        INSERT INTO "{schema}"."association_profile"
            (profile_id, name, summary, description, contact, updated_at)
        VALUES (
            'default', '医工融合卓越工程师协会',
            '面向协会成员和暑期训练营学员的工程能力培养组织。',
            '围绕课程学习、工程实践、作业汇报和工程师等级认定，统一沉淀成员、路线、课程任务、学习记录、材料审核和认定结果。此处内容为本地联调演示资料。',
            '请通过协会管理员联系（本地演示）', now()
        )
        ON CONFLICT (profile_id) DO UPDATE SET
            name = EXCLUDED.name, summary = EXCLUDED.summary,
            description = EXCLUDED.description, contact = EXCLUDED.contact,
            updated_at = EXCLUDED.updated_at
    """))


def _write_chat(connection, schema: str) -> None:
    for index, account_id in enumerate(SELECTED_ACCOUNT_IDS, start=1):
        session_id = f"{PREFIX}chat-{index:02d}"
        recent = index <= 10
        updated_at = datetime(2026, 12, 24 if recent else 12, 10 + (index % 8), 0, tzinfo=timezone.utc)
        expires_at = updated_at.replace(day=updated_at.day + 7)
        title, answer = CHAT_TEXT[(index - 1) % len(CHAT_TEXT)]
        if index % 3 == 0:
            title = f"{title} · {index:02d}"
        connection.execute(sa.text(f"""
            INSERT INTO "{schema}"."chat_session"
                (id, account_id, title, created_at, updated_at, expires_at)
            VALUES (:id, :account_id, :title, :created_at, :updated_at, :expires_at)
        """), {"id": session_id, "account_id": account_id, "title": title,
                 "created_at": updated_at.replace(minute=0), "updated_at": updated_at, "expires_at": expires_at})
        connection.execute(sa.text(f"""
            INSERT INTO "{schema}"."chat_message" (message_id, session_id, role, text, created_at)
            VALUES (:message_id, :session_id, 'user', :text, :created_at)
        """), {"message_id": f"{PREFIX}message-{index:02d}-user", "session_id": session_id,
                 "text": title.replace(" · ", "："), "created_at": updated_at.replace(minute=1)})
        connection.execute(sa.text(f"""
            INSERT INTO "{schema}"."chat_message" (message_id, session_id, role, text, created_at)
            VALUES (:message_id, :session_id, 'assistant', :text, :created_at)
        """), {"message_id": f"{PREFIX}message-{index:02d}-assistant", "session_id": session_id,
                 "text": answer, "created_at": updated_at.replace(minute=2)})


def main() -> None:
    schema = _schema_name()
    engine = database_engine(_connection_url())
    with engine.begin() as connection:
        selected = _fetch_selected(connection, schema)
        _cleanup_owned_rows(connection, schema)
        _ensure_operator(connection, schema)
        _write_route_release(connection, schema)
        _write_progress(connection, schema)
        _write_projects(connection, schema)
        _write_badges(connection, schema)
        _write_certifications(connection, schema)
        _write_association_profile_if_empty(connection, schema)
        _write_chat(connection, schema)

    print(f"seeded profile-page demo data for {len(selected)} of 30 local accounts")
    for account_id in SELECTED_ACCOUNT_IDS:
        row = selected[account_id]
        print(f"- {row['username']} / {row['name']} / {account_id}")
    print("model API 配置未写入：没有伪造 API Key；协会资料是所有账号共享的本地演示资料。")


if __name__ == "__main__":
    main()
