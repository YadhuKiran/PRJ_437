"""Safety plans (Module 3).

Revision ID: 0003_safety_plans
Revises: 0002_evidence_vault
Create Date: 2026-12-01
"""
from alembic import op
import sqlalchemy as sa

revision = "0003_safety_plans"
down_revision = "0002_evidence_vault"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "safety_plans",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "report_id", sa.Integer(),
            sa.ForeignKey("reports.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column(
            "owner_id", sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True,
        ),
        sa.Column("content", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("report_id", name="uq_safety_plans_report_id"),
    )


def downgrade() -> None:
    op.drop_table("safety_plans")
