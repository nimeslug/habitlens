"""add written total to days

Revision ID: d55c20db4f44
Revises: 670f70d240c4
Create Date: 2026-12-12 23:43:01.721071

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d55c20db4f44"
down_revision: str | Sequence[str] | None = "670f70d240c4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("days", sa.Column("written_total", sa.Integer(), nullable=True))
    # Autogenerate var olan tablolara eklenen check constraint'leri görmez; elle ekliyoruz.
    op.create_check_constraint(
        "written_total_range", "days", "written_total IS NULL OR written_total BETWEEN 0 AND 12"
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(op.f("ck_days_written_total_range"), "days", type_="check")
    op.drop_column("days", "written_total")
