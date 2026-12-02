"""Case collaboration entries.

Revision ID: 0006_case_collaboration
Revises: 0005_case_assignments
Create Date: 2026-12-02
"""
from alembic import op
import sqlalchemy as sa

revision = "0006_case_collaboration"
down_revision = "0005_case_assignments"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "collaboration_entries",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "report_id", sa.Integer(),
            sa.ForeignKey("reports.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column(
            "author_id", sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True,
        ),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column(
            "assigned_to", sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True,
        ),
        sa.Column("due_at", sa.String(50), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_collaboration_entries_report_id", "collaboration_entries", ["report_id"])
    op.create_index("ix_collaboration_entries_author_id", "collaboration_entries", ["author_id"])
    op.create_index("ix_collaboration_entries_assigned_to", "collaboration_entries", ["assigned_to"])


def downgrade() -> None:
    op.drop_index("ix_collaboration_entries_assigned_to", table_name="collaboration_entries")
    op.drop_index("ix_collaboration_entries_author_id", table_name="collaboration_entries")
    op.drop_index("ix_collaboration_entries_report_id", table_name="collaboration_entries")
    op.drop_table("collaboration_entries")
