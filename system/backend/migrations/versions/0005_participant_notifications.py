"""признаки получателя уведомлений о действиях участников

1. participants.notify_bot_registration — уведомлять о регистрации в боте.
2. participants.notify_event_registration — уведомлять о записи на мероприятие.
3. participants.notify_level_subscription — уведомлять о подписке на уровни.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-01 18:00:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('participants') as batch:
        batch.add_column(sa.Column('notify_bot_registration', sa.Boolean(), nullable=False,
                                   server_default=sa.false()))
        batch.add_column(sa.Column('notify_event_registration', sa.Boolean(), nullable=False,
                                   server_default=sa.false()))
        batch.add_column(sa.Column('notify_level_subscription', sa.Boolean(), nullable=False,
                                   server_default=sa.false()))


def downgrade() -> None:
    with op.batch_alter_table('participants') as batch:
        batch.drop_column('notify_level_subscription')
        batch.drop_column('notify_event_registration')
        batch.drop_column('notify_bot_registration')
