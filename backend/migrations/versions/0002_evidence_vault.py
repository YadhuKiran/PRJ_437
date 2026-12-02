"""Evidence vault: encrypted evidence metadata, access log, integrity history
and redaction records.

Revision ID: 0002_evidence_vault
Revises: 0001_baseline
Create Date: 2026-12-01
"""
from alembic import op
import sqlalchemy as sa

revision = "0002_evidence_vault"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "evidence",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "report_id", sa.Integer(),
            sa.ForeignKey("reports.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("category", sa.String(length=40), nullable=False, server_default="other"),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("incident_date", sa.String(length=50), nullable=True),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("mime_type", sa.String(length=120), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("storage_key", sa.String(length=255), nullable=False),
        sa.Column("encryption", sa.String(length=40), nullable=False, server_default="AES-256-GCM"),
        sa.Column(
            "parent_evidence_id", sa.Uuid(),
            sa.ForeignKey("evidence.id", ondelete="SET NULL"), nullable=True,
        ),
        sa.Column("is_redacted", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.Column(
            "created_by", sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("integrity_verified_at", sa.DateTime(), nullable=True),
        sa.Column("integrity_ok", sa.Boolean(), nullable=True),
        sa.UniqueConstraint("storage_key", name="uq_evidence_storage_key"),
    )
    op.create_index("ix_evidence_report_id", "evidence", ["report_id"])

    op.create_table(
        "evidence_access_log",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "evidence_id", sa.Uuid(),
            sa.ForeignKey("evidence.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("actor_id", sa.Integer(), nullable=True),
        sa.Column("actor_role", sa.String(length=20), nullable=True),
        sa.Column("action", sa.String(length=40), nullable=False),
        sa.Column("ip_hash", sa.String(length=64), nullable=True),
        sa.Column("at", sa.DateTime(), nullable=True),
    )
    op.create_index(
        "ix_evidence_access_log_evidence_id", "evidence_access_log", ["evidence_id"]
    )

    op.create_table(
        "evidence_integrity_record",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "evidence_id", sa.Uuid(),
            sa.ForeignKey("evidence.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("sha256_recorded", sa.String(length=64), nullable=False),
        sa.Column("sha256_observed", sa.String(length=64), nullable=False),
        sa.Column("ok", sa.Boolean(), nullable=False),
        sa.Column(
            "checked_by", sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True,
        ),
        sa.Column("checked_at", sa.DateTime(), nullable=True),
    )
    op.create_index(
        "ix_evidence_integrity_record_evidence_id",
        "evidence_integrity_record", ["evidence_id"],
    )

    op.create_table(
        "redaction_record",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "original_evidence_id", sa.Uuid(),
            sa.ForeignKey("evidence.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column(
            "redacted_evidence_id", sa.Uuid(),
            sa.ForeignKey("evidence.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("regions", sa.JSON(), nullable=True),
        sa.Column(
            "created_by", sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(), nullable=True),
    )
    op.create_index(
        "ix_redaction_record_original_evidence_id",
        "redaction_record", ["original_evidence_id"],
    )
    op.create_index(
        "ix_redaction_record_redacted_evidence_id",
        "redaction_record", ["redacted_evidence_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_redaction_record_redacted_evidence_id", table_name="redaction_record")
    op.drop_index("ix_redaction_record_original_evidence_id", table_name="redaction_record")
    op.drop_table("redaction_record")

    op.drop_index(
        "ix_evidence_integrity_record_evidence_id", table_name="evidence_integrity_record"
    )
    op.drop_table("evidence_integrity_record")

    op.drop_index("ix_evidence_access_log_evidence_id", table_name="evidence_access_log")
    op.drop_table("evidence_access_log")

    op.drop_index("ix_evidence_report_id", table_name="evidence")
    op.drop_table("evidence")
