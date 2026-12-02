"""Drop redundant unique indexes created by 0001_baseline.

Revision ID: 0004_drop_redundant_indexes
Revises: 0003_safety_plans
Create Date: 2026-12-01
"""
from alembic import op

revision = "0004_drop_redundant_indexes"
down_revision = "0003_safety_plans"
branch_labels = None
depends_on = None

INDEXES = (
    ("ix_reports_case_id", "reports", ["case_id"]),
    ("ix_risk_assessments_report_id", "risk_assessments", ["report_id"]),
)


def upgrade() -> None:
    for index_name, table_name, columns in INDEXES:
        op.drop_index(index_name, table_name=table_name, if_exists=True)


def downgrade() -> None:
    for index_name, table_name, columns in INDEXES:
        op.create_index(index_name, table_name, columns, unique=True, if_not_exists=True)
