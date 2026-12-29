"""补齐成就项目、等级发布、证书材料与历史聊天的空结构。"""

import os
import re

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0014_profile_pages"
down_revision = "0013_profile_settings"
branch_labels = None
depends_on = None


def _schema() -> str:
    """读取并校验业务 schema，防止标识符插值越界。"""

    schema = os.environ.get("BUSINESS_SCHEMA", "zg")
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", schema):
        raise ValueError("BUSINESS_SCHEMA 只能包含标准 SQL 标识符字符")
    return schema


def upgrade() -> None:
    """只创建四个个人页面所需的结构，不写入业务数据。"""

    schema = _schema()
    op.create_table(
        "learning_route_release",
        sa.Column("route_id", sa.Text(), sa.ForeignKey(f"{schema}.route.route_id", ondelete="CASCADE"), primary_key=True),
        sa.Column("published_updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("snapshot", postgresql.JSONB(), nullable=False),
        sa.CheckConstraint("jsonb_typeof(snapshot) = 'object'", name="ck_learning_route_release_snapshot_object"),
        schema=schema,
    )
    op.create_table(
        "certification_application_material",
        sa.Column(
            "certification_id",
            sa.Text(),
            sa.ForeignKey(f"{schema}.certification.certification_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "student_id",
            sa.Text(),
            sa.ForeignKey(f"{schema}.account.account_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("course_id", sa.Text(), sa.ForeignKey(f"{schema}.course.course_id"), nullable=False),
        sa.Column("submission_id", sa.Text(), sa.ForeignKey(f"{schema}.submission.submission_id"), nullable=True),
        sa.PrimaryKeyConstraint("certification_id", "course_id"),
        sa.UniqueConstraint("certification_id", "student_id", "course_id", name="uq_cert_application_material_owner"),
        schema=schema,
    )
    op.create_index(
        "ix_certification_application_material_student",
        "certification_application_material",
        ["student_id", "certification_id"],
        schema=schema,
    )
    op.create_table(
        "achievement_project",
        sa.Column("project_id", sa.Text(), primary_key=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("status IN ('active', 'completed', 'unknown')", name="ck_achievement_project_status"),
        schema=schema,
    )
    op.create_table(
        "project_member",
        sa.Column(
            "project_id",
            sa.Text(),
            sa.ForeignKey(f"{schema}.achievement_project.project_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "account_id",
            sa.Text(),
            sa.ForeignKey(f"{schema}.account.account_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("role", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("project_id", "account_id"),
        schema=schema,
    )
    op.create_index("ix_project_member_account", "project_member", ["account_id"], schema=schema)
    op.create_table(
        "chat_session",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column(
            "account_id",
            sa.Text(),
            sa.ForeignKey(f"{schema}.account.account_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("length(btrim(id)) > 0", name="ck_chat_session_id_nonempty"),
        sa.CheckConstraint("length(btrim(title)) > 0", name="ck_chat_session_title_nonempty"),
        schema=schema,
    )
    op.create_index("ix_chat_session_account_updated", "chat_session", ["account_id", "updated_at"], schema=schema)
    op.create_table(
        "chat_message",
        sa.Column("message_id", sa.Text(), primary_key=True),
        sa.Column(
            "session_id",
            sa.Text(),
            sa.ForeignKey(f"{schema}.chat_session.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("role IN ('user', 'assistant')", name="ck_chat_message_role"),
        sa.CheckConstraint("length(btrim(text)) > 0", name="ck_chat_message_text_nonempty"),
        schema=schema,
    )
    op.create_index("ix_chat_message_session_created", "chat_message", ["session_id", "created_at"], schema=schema)


def downgrade() -> None:
    """个人页面空结构不自动降级，避免误删已产生的历史数据。"""

    raise RuntimeError("个人页面结构不支持自动降级删除，请先执行经审批的数据归档方案")
