"""补齐资料页座位/身份字段与设置页持久化结构。"""

import os
import re

import sqlalchemy as sa
from alembic import op

revision = "0013_profile_settings"
down_revision = "0012_course_completion"
branch_labels = None
depends_on = None


def _schema() -> str:
    schema = os.environ.get("BUSINESS_SCHEMA", "zg")
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", schema):
        raise ValueError("BUSINESS_SCHEMA 只能包含标准 SQL 标识符字符")
    return schema


def upgrade() -> None:
    schema = _schema()
    op.add_column("account", sa.Column("notification_updated_at", sa.DateTime(timezone=True)), schema=schema)
    op.add_column("account_profile_extension", sa.Column("identity_label", sa.Text()), schema=schema)
    op.add_column("account_profile_extension", sa.Column("camp_year", sa.Integer()), schema=schema)
    op.add_column("account_profile_extension", sa.Column("classroom", sa.Text()), schema=schema)
    op.add_column("account_profile_extension", sa.Column("seat_number", sa.Text()), schema=schema)
    op.create_check_constraint(
        "ck_account_profile_extension_camp_year",
        "account_profile_extension",
        "camp_year IS NULL OR camp_year BETWEEN 1900 AND 2200",
        schema=schema,
    )
    op.create_table(
        "association_profile",
        sa.Column("profile_id", sa.Text(), primary_key=True),
        sa.Column("name", sa.Text()),
        sa.Column("summary", sa.Text()),
        sa.Column("description", sa.Text()),
        sa.Column("contact", sa.Text()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        schema=schema,
    )
    op.create_table(
        "account_model_api_config",
        sa.Column("account_id", sa.Text(), sa.ForeignKey(f"{schema}.account.account_id", ondelete="CASCADE"), primary_key=True),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("base_url", sa.Text()),
        sa.Column("api_key_ciphertext", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.CheckConstraint("provider IN ('openai','deepseek','openai_compatible')", name="ck_account_model_api_provider"),
        schema=schema,
    )


def downgrade() -> None:
    schema = _schema()
    op.drop_table("account_model_api_config", schema=schema)
    op.drop_table("association_profile", schema=schema)
    op.drop_constraint("ck_account_profile_extension_camp_year", "account_profile_extension", schema=schema, type_="check")
    for name in ("seat_number", "classroom", "camp_year", "identity_label"):
        op.drop_column("account_profile_extension", name, schema=schema)
    op.drop_column("account", "notification_updated_at", schema=schema)
