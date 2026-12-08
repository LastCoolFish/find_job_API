"""group vacancy notifications by parser run"""

from alembic import op
import sqlalchemy as sa

revision = "f51c40d893a7"
down_revision = "a27c9df842b1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "vacancy_import_runs",
        sa.Column("run_id", sa.Uuid(), primary_key=True),
        sa.Column("status", sa.String(16), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_vacancy_import_runs_ready", "vacancy_import_runs", ["finished_at", "run_id"],
        postgresql_where=sa.text("finished_at IS NOT NULL AND processed_at IS NULL"),
    )
    op.add_column("vacancy_import_batches", sa.Column("run_id", sa.Uuid(), nullable=True))
    op.create_foreign_key("fk_import_batches_run", "vacancy_import_batches", "vacancy_import_runs", ["run_id"], ["run_id"])
    op.create_index("ix_vacancy_import_batches_run_id", "vacancy_import_batches", ["run_id"])
    op.add_column("notifications", sa.Column("run_id", sa.Uuid(), nullable=True))
    op.add_column("notifications", sa.Column("matched_count", sa.Integer(), nullable=True))
    op.add_column("notifications", sa.Column("total_count", sa.Integer(), nullable=True))
    op.alter_column("notifications", "vacancy_id", nullable=True)
    op.create_foreign_key("fk_notifications_run", "notifications", "vacancy_import_runs", ["run_id"], ["run_id"])
    op.create_unique_constraint("uq_notifications_run_user", "notifications", ["run_id", "user_id"])
    op.create_check_constraint(
        "ck_notifications_target", "notifications",
        "(run_id IS NULL AND vacancy_id IS NOT NULL AND matched_count IS NULL AND total_count IS NULL) OR "
        "(run_id IS NOT NULL AND vacancy_id IS NULL AND matched_count IS NOT NULL AND total_count IS NOT NULL "
        "AND matched_count >= 0 AND total_count > 0 AND matched_count <= total_count)",
    )


def downgrade() -> None:
    op.execute("DELETE FROM notifications WHERE run_id IS NOT NULL")
    op.execute("UPDATE vacancy_import_batches SET processed_at = now() WHERE run_id IS NOT NULL AND processed_at IS NULL")
    op.drop_constraint("ck_notifications_target", "notifications", type_="check")
    op.drop_constraint("uq_notifications_run_user", "notifications", type_="unique")
    op.drop_constraint("fk_notifications_run", "notifications", type_="foreignkey")
    op.alter_column("notifications", "vacancy_id", nullable=False)
    op.drop_column("notifications", "total_count")
    op.drop_column("notifications", "matched_count")
    op.drop_column("notifications", "run_id")
    op.drop_index("ix_vacancy_import_batches_run_id", table_name="vacancy_import_batches")
    op.drop_constraint("fk_import_batches_run", "vacancy_import_batches", type_="foreignkey")
    op.drop_column("vacancy_import_batches", "run_id")
    op.drop_table("vacancy_import_runs")
