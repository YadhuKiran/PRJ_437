"""add mfa_secret to users

Revision ID: 0007_add_mfa_secret
Revises: 0006_case_collaboration
Create Date: 2026-12-02 14:00:00.000000

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = "0007_add_mfa_secret"
down_revision = "0006_case_collaboration"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("mfa_secret", sa.String(), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "mfa_secret")