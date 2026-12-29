"""为账号增加可持久化的 AI 上下文表。"""

import os
import re

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0015_account_ai_context"
down_revision = "0014_profile_pages"
branch_labels = None
depends_on = None


def _schema() -> str:
    schema = os.environ.get("BUSINESS_SCHEMA", "zg")
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", schema):
        raise ValueError("BUSINESS_SCHEMA 只能包含标准 SQL 标识符字符")
    return schema


def upgrade() -> None:
    schema = _schema()
    op.create_table(
        "account_ai_context",
        sa.Column("conversation_id", sa.Text(), primary_key=True),
        sa.Column(
            "account_id", sa.Text(),
            sa.ForeignKey(f"{schema}.account.account_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("messages", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("jsonb_typeof(messages) = 'array'", name="ck_account_ai_context_messages_array"),
        schema=schema,
    )
    op.create_index("ix_account_ai_context_account_updated", "account_ai_context", ["account_id", "updated_at"], schema=schema)


def downgrade() -> None:
    schema = _schema()
    op.drop_index("ix_account_ai_context_account_updated", table_name="account_ai_context", schema=schema)
    op.drop_table("account_ai_context", schema=schema)
