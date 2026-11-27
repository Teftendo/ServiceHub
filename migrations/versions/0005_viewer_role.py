"""Add the read-only demonstration viewer role.

Revision ID: 0005_viewer
Revises: 0004_finance
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0005_viewer"
down_revision: str | Sequence[str] | None = "0004_finance"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.drop_constraint(op.f("ck_users_valid_role"), type_="check")
        batch_op.create_check_constraint(
            op.f("ck_users_valid_role"), "role IN ('admin', 'technician', 'viewer')"
        )


def downgrade() -> None:
    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.drop_constraint(op.f("ck_users_valid_role"), type_="check")
        batch_op.create_check_constraint(
            op.f("ck_users_valid_role"), "role IN ('admin', 'technician')"
        )
