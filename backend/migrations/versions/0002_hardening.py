"""Columns for account security, execution integrity and audit hash chaining.

Each column is added only if absent: a fresh database already has it from 0001.

Revision ID: 0002
"""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def _columns() -> list[tuple[str, sa.Column]]:
    when = sa.DateTime(timezone=True)
    return [
        ("users", sa.Column("failed_login_count", sa.Integer(), nullable=False, server_default="0")),
        ("users", sa.Column("locked_until", when)),
        ("users", sa.Column("token_version", sa.Integer(), nullable=False, server_default="0")),
        ("users", sa.Column("mfa_enabled", sa.Boolean(), nullable=False, server_default=sa.false())),
        ("users", sa.Column("mfa_secret", sa.Text())),
        ("users", sa.Column("mfa_last_step", sa.Integer())),
        ("report_executions", sa.Column("report_version", sa.Integer())),
        ("report_executions", sa.Column("file_sha256", sa.String(64))),
        ("report_executions", sa.Column("failure_code", sa.String(32))),
        ("report_template_versions", sa.Column("connection_id", sa.Integer())),
        ("audit_logs", sa.Column("prev_hash", sa.String(80))),
        ("audit_logs", sa.Column("entry_hash", sa.String(80))),
    ]


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    for table, column in _columns():
        if column.name not in {c["name"] for c in inspector.get_columns(table)}:
            op.add_column(table, column)


def downgrade() -> None:
    for table, column in reversed(_columns()):
        op.drop_column(table, column.name)
