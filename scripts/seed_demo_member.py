"""写入本地资料页与设置页联调所需的30个合成学员。"""

from __future__ import annotations

import os
import re

import sqlalchemy as sa

from app.core.database import database_engine
from app.core.security import password_hasher


NAMES = [
    "林诗栋", "陈思远", "周子轩", "李欣怡", "王浩然", "张雨桐", "刘宇航", "黄思琪",
    "赵梓涵", "吴俊杰", "徐梦瑶", "孙嘉诚", "胡雅婷", "朱文博", "高语嫣", "何俊熙",
    "郭子涵", "马晨曦", "罗逸飞", "梁心怡", "宋昊宇", "郑婉清", "谢承泽", "唐诗涵",
    "韩宇辰", "冯若琳", "彭博文", "曾可欣", "蒋明轩", "蔡安琪",
]
SCHOOLS = ["海南大学", "湖北科技学院", "广东医科大学", "深圳大学"]
MAJORS = ["应用物理学", "生物医学工程", "智能医学工程", "临床医学"]
IDENTITIES = ["学员", "助教", "部长"]
ENGINEER_LEVELS = ["", "初级工程师", "中级工程师", "高级工程师", "卓越工程师"]
DEPARTMENTS = ["", "培训部", "宣传部"]
CLASSROOMS = ["A2-213", "A2-217"]
YEARS = list(range(2025, 1995, -1))

DEFAULTS = {
    "DEMO_ACCOUNT_ID": "demo-linshidong-2025",
    "DEMO_USERNAME": "xueyuan_linshidong",
    "DEMO_NAME": "林诗栋",
    "DEMO_SCHOOL": "海南大学",
    "DEMO_MAJOR": "社会体育",
    "DEMO_GRADE": "2025级",
    "DEMO_DEPARTMENT": "",
    "DEMO_TRAINING_STATUS": "在训中",
    "DEMO_ENGINEER_LEVEL": "",
    "DEMO_AFFILIATION": "training_camp",
    "DEMO_CAMP_YEAR": "2025",
    "DEMO_CLASSROOM": "A2-213",
    "DEMO_SEAT_NUMBER": "A2-213-08",
    "DEMO_ROUTE_ID": "demo-summer-route-2025",
    "DEMO_COURSE_ID": "demo-c-course-2025",
    "DEMO_COHORT_ID": "summer-2025",
}


def env(name: str) -> str:
    return os.environ.get(name, DEFAULTS[name])


def schema_name() -> str:
    value = os.environ.get("BUSINESS_SCHEMA", "zg")
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", value):
        raise SystemExit("BUSINESS_SCHEMA 只能包含标准 SQL 标识符字符")
    return value


def required_password() -> str:
    value = os.environ.get("DEMO_PASSWORD", "")
    if not 1 <= len(value) <= 1024:
        raise SystemExit("请设置 DEMO_PASSWORD，长度须为 1 至 1024 个字符；密码不会写入仓库。")
    return value


def connection_url() -> str:
    value = os.environ.get("MIGRATION_DATABASE_URL") or os.environ.get("DATABASE_URL")
    if not value:
        raise SystemExit("请设置 MIGRATION_DATABASE_URL 或 DATABASE_URL。")
    return value


def account_rows() -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for index, name in enumerate(NAMES):
        year = YEARS[index]
        active = index % 3 != 2
        if index == 0:
            account_id = env("DEMO_ACCOUNT_ID")
            username = env("DEMO_USERNAME")
            row = {
                "account_id": account_id,
                "username": username,
                "name": env("DEMO_NAME"),
                "school": env("DEMO_SCHOOL"),
                "major": env("DEMO_MAJOR"),
                "grade": env("DEMO_GRADE"),
                "department": env("DEMO_DEPARTMENT"),
                "training_status": env("DEMO_TRAINING_STATUS"),
                "engineer_level": env("DEMO_ENGINEER_LEVEL"),
                "camp_year": int(env("DEMO_CAMP_YEAR")),
                "classroom": env("DEMO_CLASSROOM"),
                "seat_number": env("DEMO_SEAT_NUMBER"),
                "camp_periods": [int(env("DEMO_CAMP_YEAR")), int(env("DEMO_CAMP_YEAR")) - 1],
                "identity_label": "学员",
                "role": "student",
            }
        else:
            classroom = CLASSROOMS[index % len(CLASSROOMS)]
            role = "student" if index < 10 else "ta" if index < 20 else "mgmt"
            username_prefix = {"student": "xueyuan", "ta": "zhujiao", "mgmt": "buzhang"}[role]
            row = {
                "account_id": f"synthetic-student-{index + 1:02d}",
                "username": f"{username_prefix}_{index + 1:02d}",
                "name": name,
                "school": SCHOOLS[index % len(SCHOOLS)],
                "major": MAJORS[index % len(MAJORS)],
                "grade": f"{year}级",
                "department": DEPARTMENTS[index % len(DEPARTMENTS)],
                "training_status": "在训中" if active else "未在训",
                "engineer_level": ENGINEER_LEVELS[index % len(ENGINEER_LEVELS)],
                "camp_year": year,
                "classroom": classroom,
                "seat_number": f"{classroom}-{index + 1:02d}",
                "camp_periods": [year, year - 1] if not active else [year],
                "identity_label": {"student": "学员", "ta": "助教", "mgmt": "部长"}[role],
                "role": role,
            }
        row["affiliation"] = env("DEMO_AFFILIATION")
        rows.append(row)
    return rows


def main() -> None:
    schema = schema_name()
    password_hash = password_hasher.hash(required_password())
    route_id = env("DEMO_ROUTE_ID")
    course_id = env("DEMO_COURSE_ID")
    cohort_id = env("DEMO_COHORT_ID")
    rows = account_rows()
    owner_id = rows[0]["account_id"]
    engine = database_engine(connection_url())

    with engine.begin() as connection:
        connection.execute(sa.text(f'ALTER TABLE "{schema}"."account" ADD COLUMN IF NOT EXISTS session_id uuid'))
        connection.execute(sa.text(f'ALTER TABLE "{schema}"."account" ADD COLUMN IF NOT EXISTS notification_updated_at timestamptz'))
        connection.execute(sa.text(f'''
            CREATE TABLE IF NOT EXISTS "{schema}"."account_profile_extension" (
                account_id text PRIMARY KEY REFERENCES "{schema}"."account"(account_id) ON DELETE CASCADE,
                affiliation text CHECK (affiliation IN ('training_camp', 'association')),
                association_status text,
                camp_periods integer[],
                identity_label text,
                camp_year integer CHECK (camp_year IS NULL OR camp_year BETWEEN 1900 AND 2200),
                classroom text,
                seat_number text,
                created_at timestamptz NOT NULL DEFAULT now(),
                updated_at timestamptz NOT NULL DEFAULT now()
            )
        '''))
        for statement in (
            f'ALTER TABLE "{schema}"."account_profile_extension" ADD COLUMN IF NOT EXISTS identity_label text',
            f'ALTER TABLE "{schema}"."account_profile_extension" ADD COLUMN IF NOT EXISTS camp_year integer',
            f'ALTER TABLE "{schema}"."account_profile_extension" ADD COLUMN IF NOT EXISTS classroom text',
            f'ALTER TABLE "{schema}"."account_profile_extension" ADD COLUMN IF NOT EXISTS seat_number text',
        ):
            connection.execute(sa.text(statement))
        connection.execute(sa.text(f'''
            CREATE TABLE IF NOT EXISTS "{schema}"."association_profile" (
                profile_id text PRIMARY KEY, name text, summary text, description text,
                contact text, updated_at timestamptz NOT NULL DEFAULT now()
            )
        '''))
        connection.execute(sa.text(f'''
            CREATE TABLE IF NOT EXISTS "{schema}"."account_model_api_config" (
                account_id text PRIMARY KEY REFERENCES "{schema}"."account"(account_id) ON DELETE CASCADE,
                provider text NOT NULL CHECK (provider IN ('openai','deepseek','openai_compatible')),
                model text NOT NULL, base_url text, api_key_ciphertext text NOT NULL,
                created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now()
            )
        '''))

        # 仅清理本脚本负责的合成账号，绝不触碰其他业务账号。
        for table, column in (("enrollment", "account_id"), ("certification", "student_id"), ("account_model_api_config", "account_id"), ("account_profile_extension", "account_id")):
            connection.execute(sa.text(f'DELETE FROM "{schema}"."{table}" WHERE "{column}" LIKE \'synthetic-student-%\''))
        connection.execute(sa.text(f'DELETE FROM "{schema}"."account" WHERE account_id LIKE \'synthetic-student-%\''))
        for row in rows:
            connection.execute(sa.text(f'''
                INSERT INTO "{schema}"."account" (
                    account_id, username, password_hash, name, school, major, grade,
                    student_number, department, training_status, engineer_level, roles,
                    route_id, theme, layout, notify_master, notify_forum,
                    notify_learning, notify_agent, session_id, notification_updated_at
                ) VALUES (
                    :account_id, :username, :password_hash, :name, :school, :major, :grade,
                    NULL, :department, :training_status, :engineer_level, ARRAY[:role]::text[],
                    :route_id, 'light', 'standard', true, true, true, false, NULL, NULL
                )
                ON CONFLICT (account_id) DO UPDATE SET
                    username = EXCLUDED.username, password_hash = EXCLUDED.password_hash,
                    name = EXCLUDED.name, school = EXCLUDED.school, major = EXCLUDED.major,
                    grade = EXCLUDED.grade, department = EXCLUDED.department,
                    training_status = EXCLUDED.training_status, engineer_level = EXCLUDED.engineer_level,
                    roles = EXCLUDED.roles, route_id = EXCLUDED.route_id, theme = EXCLUDED.theme,
                    layout = EXCLUDED.layout, session_id = NULL
            '''), {**row, "password_hash": password_hash, "route_id": route_id})
            connection.execute(sa.text(f'''
                INSERT INTO "{schema}"."account_profile_extension" (
                    account_id, affiliation, association_status, camp_periods, identity_label,
                    camp_year, classroom, seat_number, created_at, updated_at
                ) VALUES (:account_id, :affiliation, NULL, :camp_periods, :identity_label,
                          :camp_year, :classroom, :seat_number, now(), now())
                ON CONFLICT (account_id) DO UPDATE SET
                    affiliation = EXCLUDED.affiliation, association_status = EXCLUDED.association_status,
                    camp_periods = EXCLUDED.camp_periods, identity_label = EXCLUDED.identity_label,
                    camp_year = EXCLUDED.camp_year, classroom = EXCLUDED.classroom,
                    seat_number = EXCLUDED.seat_number, updated_at = now()
            '''), row)

        connection.execute(sa.text(f'''
            INSERT INTO "{schema}"."route" (
                route_id, name, level, description, status, created_by, created_at, updated_at, period
            ) VALUES (:route_id, '暑期训练营路线', '初阶', '个人资料页联调路线', 'published', :owner, now(), now(), :cohort)
            ON CONFLICT (route_id) DO UPDATE SET updated_at = now(), status = 'published', period = EXCLUDED.period
        '''), {"route_id": route_id, "owner": owner_id, "cohort": cohort_id})
        connection.execute(sa.text(f'''
            INSERT INTO "{schema}"."course" (
                course_id, name, level, description, status, created_by, created_at, updated_at, teacher_id
            ) VALUES (:course_id, 'C语言程序设计', '初阶', '资料页统一联调课程', 'published', :owner, now(), now(), :owner)
            ON CONFLICT (course_id) DO UPDATE SET name = EXCLUDED.name, status = 'published', updated_at = now()
        '''), {"course_id": course_id, "owner": owner_id})
        connection.execute(sa.text(f'''
            INSERT INTO "{schema}"."course_cohort" (course_id, cohort_id, pos)
            VALUES (:course_id, :cohort, 1)
            ON CONFLICT (course_id, cohort_id) DO UPDATE SET pos = 1
        '''), {"course_id": course_id, "cohort": cohort_id})
        connection.execute(sa.text(f'''
            INSERT INTO "{schema}"."route_course" (route_id, pos, course_id, period)
            VALUES (:route_id, 1, :course_id, :cohort)
            ON CONFLICT (route_id, pos) DO UPDATE SET course_id = EXCLUDED.course_id, period = EXCLUDED.period
        '''), {"route_id": route_id, "course_id": course_id, "cohort": cohort_id})
        chapter_id = f"{course_id}-ch1"
        task_id = f"{course_id}-task1"
        connection.execute(sa.text(f'''
            INSERT INTO "{schema}"."chapter" (course_id, chapter_id, pos, name, no)
            VALUES (:course_id, :chapter_id, 1, 'C语言基础', '01')
            ON CONFLICT (course_id, chapter_id) DO UPDATE SET name = EXCLUDED.name, pos = 1
        '''), {"course_id": course_id, "chapter_id": chapter_id})
        connection.execute(sa.text(f'''
            INSERT INTO "{schema}"."task" (
                course_id, chapter_id, task_id, pos, name, description,
                estimated_minutes, counts_toward_progress, no
            ) VALUES (:course_id, :chapter_id, :task_id, 1, '变量与数据类型', '了解 C 语言变量和基本数据类型。', 30, true, '01')
            ON CONFLICT (course_id, chapter_id, task_id) DO UPDATE SET name = EXCLUDED.name, pos = 1
        '''), {"course_id": course_id, "chapter_id": chapter_id, "task_id": task_id})
        for row in rows:
            connection.execute(sa.text(f'''
                INSERT INTO "{schema}"."enrollment" (
                    account_id, course_id, completed, submission_id, assistant_account_id, started_at, finished_at
                ) VALUES (:account_id, :course_id, false, NULL, NULL, now(), NULL)
                ON CONFLICT (account_id, course_id) DO UPDATE SET completed = false, finished_at = NULL
            '''), {"account_id": row["account_id"], "course_id": course_id})
            connection.execute(sa.text(f'DELETE FROM "{schema}"."certification" WHERE student_id = :account_id'), {"account_id": row["account_id"]})

    print(f"seeded {len(rows)} synthetic accounts and course={course_id}")


if __name__ == "__main__":
    main()
