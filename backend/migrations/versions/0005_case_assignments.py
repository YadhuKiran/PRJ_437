"""Case-level assignment grants.

Revision ID: 0005_case_assignments
Revises: 0004_drop_redundant_indexes
Create Date: 2026-12-02
"""
from alembic import op
import sqlalchemy as sa

revision = "0005_case_assignments"
down_revision = "0004_drop_redundant_indexes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "case_assignments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "report_id", sa.Integer(),
            sa.ForeignKey("reports.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column(
            "user_id", sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column(
            "assigned_by", sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("report_id", "user_id", name="uq_case_assignments_report_user"),
    )
    op.create_index("ix_case_assignments_report_id", "case_assignments", ["report_id"])
    op.create_index("ix_case_assignments_user_id", "case_assignments", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_case_assignments_user_id", table_name="case_assignments")
    op.drop_index("ix_case_assignments_report_id", table_name="case_assignments")
    op.drop_table("case_assignments")
