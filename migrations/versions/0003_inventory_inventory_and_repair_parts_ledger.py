"""inventory and repair parts ledger

Revision ID: 0003_inventory
Revises: 0002_operations
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_inventory"
down_revision: str | Sequence[str] | None = "0002_operations"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Additive tables only; all existing workshop data remains untouched.
    op.create_table(
        "suppliers",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("contact_name", sa.String(length=100), nullable=False),
        sa.Column("email", sa.String(length=254), nullable=False),
        sa.Column("phone", sa.String(length=40), nullable=False),
        sa.Column("address", sa.String(length=300), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_suppliers")),
    )
    op.create_table(
        "parts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("sku", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("category", sa.String(length=30), nullable=False),
        sa.Column("compatible_models", sa.JSON(), nullable=False),
        sa.Column("supplier_id", sa.Integer(), nullable=True),
        sa.Column("purchase_price_cents", sa.Integer(), nullable=False),
        sa.Column("sale_price_cents", sa.Integer(), nullable=False),
        sa.Column("on_hand", sa.Integer(), nullable=False),
        sa.Column("reserved", sa.Integer(), nullable=False),
        sa.Column("minimum_stock", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "minimum_stock >= 0 AND minimum_stock <= 1000000", name=op.f("ck_parts_valid_minimum")
        ),
        sa.CheckConstraint(
            "on_hand >= 0 AND on_hand <= 1000000000", name=op.f("ck_parts_valid_on_hand")
        ),
        sa.CheckConstraint(
            "purchase_price_cents BETWEEN 0 AND 100000000", name=op.f("ck_parts_valid_purchase")
        ),
        sa.CheckConstraint(
            "reserved >= 0 AND reserved <= on_hand", name=op.f("ck_parts_valid_reserved")
        ),
        sa.CheckConstraint(
            "sale_price_cents BETWEEN 0 AND 100000000", name=op.f("ck_parts_valid_sale")
        ),
        sa.ForeignKeyConstraint(
            ["supplier_id"],
            ["suppliers.id"],
            name=op.f("fk_parts_supplier_id_suppliers"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_parts")),
        sa.UniqueConstraint("sku", name=op.f("uq_parts_sku")),
    )
    with op.batch_alter_table("parts", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_parts_category"), ["category"], unique=False)
        batch_op.create_index(batch_op.f("ix_parts_is_active"), ["is_active"], unique=False)
        batch_op.create_index(batch_op.f("ix_parts_supplier_id"), ["supplier_id"], unique=False)

    op.create_table(
        "repair_parts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("repair_id", sa.Integer(), nullable=False),
        sa.Column("part_id", sa.Integer(), nullable=False),
        sa.Column("sku", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(length=20), nullable=False),
        sa.Column("purchase_price_cents", sa.Integer(), nullable=False),
        sa.Column("sale_price_cents", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "state IN ('reserved','used','released','returned')",
            name=op.f("ck_repair_parts_valid_state"),
        ),
        sa.CheckConstraint(
            "purchase_price_cents BETWEEN 0 AND 100000000",
            name=op.f("ck_repair_parts_valid_purchase"),
        ),
        sa.CheckConstraint(
            "quantity BETWEEN 1 AND 10000", name=op.f("ck_repair_parts_valid_quantity")
        ),
        sa.CheckConstraint(
            "sale_price_cents BETWEEN 0 AND 100000000", name=op.f("ck_repair_parts_valid_sale")
        ),
        sa.ForeignKeyConstraint(
            ["part_id"],
            ["parts.id"],
            name=op.f("fk_repair_parts_part_id_parts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["repair_id"],
            ["repairs.id"],
            name=op.f("fk_repair_parts_repair_id_repairs"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_repair_parts")),
    )
    with op.batch_alter_table("repair_parts", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_repair_parts_part_id"), ["part_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_repair_parts_repair_id"), ["repair_id"], unique=False)

    op.create_table(
        "stock_movements",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("part_id", sa.Integer(), nullable=False),
        sa.Column("repair_id", sa.Integer(), nullable=True),
        sa.Column("repair_part_id", sa.Integer(), nullable=True),
        sa.Column("supplier_id", sa.Integer(), nullable=True),
        sa.Column("actor_id", sa.Integer(), nullable=True),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("delta_on_hand", sa.Integer(), nullable=False),
        sa.Column("delta_reserved", sa.Integer(), nullable=False),
        sa.Column("on_hand_after", sa.Integer(), nullable=False),
        sa.Column("reserved_after", sa.Integer(), nullable=False),
        sa.Column("sku", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("purchase_price_cents", sa.Integer(), nullable=False),
        sa.Column("sale_price_cents", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(length=500), nullable=False),
        sa.Column("request_key", sa.String(length=36), nullable=False),
        sa.Column("request_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "kind IN ('opening','receipt','reserve','use','release','return',"
            "'write_off','adjustment')",
            name=op.f("ck_stock_movements_valid_kind"),
        ),
        sa.CheckConstraint(
            "on_hand_after >= 0 AND reserved_after >= 0 AND reserved_after <= on_hand_after",
            name=op.f("ck_stock_movements_valid_balance"),
        ),
        sa.CheckConstraint(
            "quantity >= 0 AND quantity <= 1000000", name=op.f("ck_stock_movements_valid_quantity")
        ),
        sa.ForeignKeyConstraint(
            ["actor_id"],
            ["users.id"],
            name=op.f("fk_stock_movements_actor_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["part_id"],
            ["parts.id"],
            name=op.f("fk_stock_movements_part_id_parts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["repair_id"],
            ["repairs.id"],
            name=op.f("fk_stock_movements_repair_id_repairs"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["repair_part_id"],
            ["repair_parts.id"],
            name=op.f("fk_stock_movements_repair_part_id_repair_parts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["supplier_id"],
            ["suppliers.id"],
            name=op.f("fk_stock_movements_supplier_id_suppliers"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_stock_movements")),
        sa.UniqueConstraint("request_key", name=op.f("uq_stock_movements_request_key")),
    )
    with op.batch_alter_table("stock_movements", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_stock_movements_actor_id"), ["actor_id"], unique=False)
        batch_op.create_index(
            batch_op.f("ix_stock_movements_created_at"), ["created_at"], unique=False
        )
        batch_op.create_index(batch_op.f("ix_stock_movements_kind"), ["kind"], unique=False)
        batch_op.create_index(batch_op.f("ix_stock_movements_part_id"), ["part_id"], unique=False)
        batch_op.create_index(
            batch_op.f("ix_stock_movements_repair_id"), ["repair_id"], unique=False
        )
        batch_op.create_index(
            batch_op.f("ix_stock_movements_repair_part_id"), ["repair_part_id"], unique=False
        )
        batch_op.create_index(
            batch_op.f("ix_stock_movements_supplier_id"), ["supplier_id"], unique=False
        )


def downgrade() -> None:
    # Additive tables only; all existing workshop data remains untouched.
    with op.batch_alter_table("stock_movements", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_stock_movements_supplier_id"))
        batch_op.drop_index(batch_op.f("ix_stock_movements_repair_part_id"))
        batch_op.drop_index(batch_op.f("ix_stock_movements_repair_id"))
        batch_op.drop_index(batch_op.f("ix_stock_movements_part_id"))
        batch_op.drop_index(batch_op.f("ix_stock_movements_kind"))
        batch_op.drop_index(batch_op.f("ix_stock_movements_created_at"))
        batch_op.drop_index(batch_op.f("ix_stock_movements_actor_id"))

    op.drop_table("stock_movements")
    with op.batch_alter_table("repair_parts", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_repair_parts_repair_id"))
        batch_op.drop_index(batch_op.f("ix_repair_parts_part_id"))

    op.drop_table("repair_parts")
    with op.batch_alter_table("parts", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_parts_supplier_id"))
        batch_op.drop_index(batch_op.f("ix_parts_is_active"))
        batch_op.drop_index(batch_op.f("ix_parts_category"))

    op.drop_table("parts")
    op.drop_table("suppliers")
