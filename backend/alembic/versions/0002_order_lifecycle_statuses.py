"""Extend orders.status CHECK constraint to support full delivery lifecycle.

Adds 'placed' and 'accepted' statuses alongside existing statuses so orders
can follow: pending_confirmation -> placed -> accepted -> preparing ->
out_for_delivery -> delivered (or cancelled).

Revision ID: 0002_order_lifecycle_statuses
Revises: 0001_initial_schema
Create Date: 2026-12-21
"""

from typing import Sequence, Union

from alembic import op

revision: str = "0002_order_lifecycle_statuses"
down_revision: Union[str, None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

OLD_STATUS_CHECK = (
    "status IN ('pending_confirmation', 'confirmed', 'preparing', "
    "'out_for_delivery', 'delivered', 'cancelled')"
)
NEW_STATUS_CHECK = (
    "status IN ('pending_confirmation', 'placed', 'accepted', 'confirmed', "
    "'preparing', 'out_for_delivery', 'delivered', 'cancelled')"
)


def upgrade() -> None:
    with op.batch_alter_table("orders") as batch_op:
        batch_op.drop_constraint("ck_orders_status", type_="check")
        batch_op.create_check_constraint("ck_orders_status", NEW_STATUS_CHECK)


def downgrade() -> None:
    with op.batch_alter_table("orders") as batch_op:
        batch_op.drop_constraint("ck_orders_status", type_="check")
        batch_op.create_check_constraint("ck_orders_status", OLD_STATUS_CHECK)
