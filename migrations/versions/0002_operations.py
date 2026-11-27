"""Customer revisions and append-only repair discussions/change records.

Revision ID: 0002_operations
Revises: 0001_initial
"""

import sqlalchemy as sa
from alembic import op

revision = "0002_operations"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade():
    # Additive ALTERs preserve the referenced customers table and all foreign keys.
    op.add_column(
        "customers", sa.Column("version", sa.Integer(), nullable=False, server_default="1")
    )
    op.add_column(
        "customers", sa.Column("updated_at", sa.Integer(), nullable=False, server_default="0")
    )
    op.execute("UPDATE customers SET updated_at = created_at")
    op.create_table(
        "repair_comments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("repair_id", sa.Integer(), nullable=False),
        sa.Column("author_id", sa.Integer(), nullable=True),
        sa.Column("visibility", sa.String(10), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("created_at", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["repair_id"], ["repairs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["author_id"], ["users.id"], ondelete="SET NULL"),
        sa.CheckConstraint("visibility IN ('internal','public')", name="valid_visibility"),
    )
    op.create_index("ix_repair_comments_repair_id", "repair_comments", ["repair_id"])
    op.create_table(
        "repair_changes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("repair_id", sa.Integer(), nullable=False),
        sa.Column("actor_id", sa.Integer(), nullable=True),
        sa.Column("kind", sa.String(80), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["repair_id"], ["repairs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["actor_id"], ["users.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_repair_changes_repair_id", "repair_changes", ["repair_id"])
    # Historical audit entries retain their real timestamp/actor, without invented field values.
    op.execute("""INSERT INTO repair_changes (repair_id, actor_id, kind, details, created_at)
        SELECT repair_id, actor_id,
               CASE WHEN from_status IS NULL THEN 'repair.created'
                    ELSE 'repair.status_changed' END,
               json_object('status', json_object('before', from_status, 'after', to_status)),
               created_at
        FROM repair_history
        UNION ALL
        SELECT entity_id, actor_id, action, '{}', created_at FROM audit_logs
        WHERE entity_type = 'repair' AND entity_id IN (SELECT id FROM repairs)
        AND action NOT IN ('repair.status_changed', 'repair.requested')
        ORDER BY created_at""")


def downgrade():
    op.drop_table("repair_changes")
    op.drop_table("repair_comments")
    op.drop_column("customers", "updated_at")
    op.drop_column("customers", "version")
