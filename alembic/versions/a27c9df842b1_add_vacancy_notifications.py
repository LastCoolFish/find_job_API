"""add vacancy notification queues

Revision ID: a27c9df842b1
Revises: d6bdab4e931c
Create Date: 2026-12-08

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = 'a27c9df842b1'
down_revision: Union[str, Sequence[str], None] = 'd6bdab4e931c'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'vacancy_import_batches',
        sa.Column('batch_id', sa.Uuid(), nullable=False),
        sa.Column('source', sa.String(12), nullable=False),
        sa.Column('vacancy_ids', postgresql.ARRAY(sa.Integer()), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('processed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.UniqueConstraint('batch_id'),
    )
    op.create_index(
        'ix_vacancy_import_batches_pending', 'vacancy_import_batches', ['id'],
        postgresql_where=sa.text('processed_at IS NULL'),
    )
    op.create_table(
        'notifications',
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('vacancy_id', sa.Integer(), sa.ForeignKey('vacancies.id', ondelete='CASCADE'), nullable=False),
        sa.Column('type', sa.String(32), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.UniqueConstraint('user_id', 'vacancy_id', 'type', name='uq_notifications_user_vacancy_type'),
    )
    op.create_index('ix_notifications_vacancy_id', 'notifications', ['vacancy_id'])
    op.create_table(
        'notification_deliveries',
        sa.Column('notification_id', sa.Integer(), sa.ForeignKey('notifications.id', ondelete='CASCADE'), nullable=False),
        sa.Column('device_id', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(16), server_default='pending', nullable=False),
        sa.Column('attempts', sa.Integer(), server_default=sa.text('0'), nullable=False),
        sa.Column('available_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.UniqueConstraint('notification_id', 'device_id', name='uq_notification_deliveries_notification_device'),
    )
    op.create_index(
        'ix_notification_deliveries_pending', 'notification_deliveries', ['available_at', 'id'],
        postgresql_where=sa.text("status = 'pending'"),
    )


def downgrade() -> None:
    op.drop_table('notification_deliveries')
    op.drop_table('notifications')
    op.drop_table('vacancy_import_batches')
