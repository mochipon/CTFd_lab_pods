"""Create lab pods table

Revision ID: 50d0b6550c07
Revises:
Create Date: 2024-05-06 00:00:00.000000

"""

from alembic import op
import sqlalchemy as sa


revision = "50d0b6550c07"
down_revision = None
branch_labels = None
depends_on = None


def upgrade(op=None):
    op.create_table(
        "lab_pods",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("team_id", sa.Integer(), unique=True, nullable=True),
        sa.ForeignKeyConstraint(["team_id"], ["teams.id"], ondelete="SET NULL"),
    )


def downgrade(op=None):
    op.drop_table("lab_pods")
