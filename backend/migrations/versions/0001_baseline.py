"""Baseline: create any table that does not exist yet. Existing tables are untouched.

Revision ID: 0001
"""
from alembic import op

import app.models  # noqa: F401
from app.database.session import Base

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    Base.metadata.create_all(bind=op.get_bind())


def downgrade() -> None:
    raise NotImplementedError("The baseline cannot be downgraded without destroying data.")
