"""add email verifications"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "48af715c02b9"
down_revision = "f51c40d893a7"
branch_labels = None
depends_on = None

purpose_enum = postgresql.ENUM(
    "registration", "email_change", name="email_verification_purpose", create_type=False,
)
status_enum = postgresql.ENUM(
    "in_progress", "blocked", name="email_verification_status", create_type=False,
)


def upgrade() -> None:
    purpose_enum.create(op.get_bind(), checkfirst=False)
    status_enum.create(op.get_bind(), checkfirst=False)

    op.add_column("users", sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True))
    op.create_table(
        "email_verifications",
        sa.Column("email_verification_id", sa.Uuid(), primary_key=True),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("purpose", purpose_enum, nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=True),
        sa.Column("code_hmac", sa.LargeBinary(32), nullable=False),
        sa.Column("status", status_enum, server_default="in_progress", nullable=False),
        sa.Column("send_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("failed_verify_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("last_sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("blocked_until", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "(purpose = 'registration' AND user_id IS NULL) OR "
            "(purpose = 'email_change' AND user_id IS NOT NULL)",
            name="ck_email_verifications_purpose_user",
        ),
        sa.CheckConstraint(
            "(status = 'in_progress' AND blocked_until IS NULL) OR "
            "(status = 'blocked' AND blocked_until IS NOT NULL)",
            name="ck_email_verifications_status_blocked_until",
        ),
        sa.CheckConstraint("octet_length(code_hmac) = 32", name="ck_email_verifications_code_hmac_size"),
        sa.CheckConstraint("send_count >= 0", name="ck_email_verifications_send_count"),
        sa.CheckConstraint("failed_verify_count >= 0", name="ck_email_verifications_failed_verify_count"),
    )
    op.create_index(
        "uq_email_verifications_registration_email", "email_verifications", ["email"], unique=True,
        postgresql_where=sa.text("purpose = 'registration'"),
    )
    op.create_index(
        "uq_email_verifications_email_change_user", "email_verifications", ["user_id"], unique=True,
        postgresql_where=sa.text("purpose = 'email_change'"),
    )


def downgrade() -> None:
    op.drop_table("email_verifications")
    op.drop_column("users", "email_verified_at")
    status_enum.drop(op.get_bind(), checkfirst=False)
    purpose_enum.drop(op.get_bind(), checkfirst=False)
