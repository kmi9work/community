"""внутренние данные участника, анкета записи на мероприятие, напоминания по типу

1. participants.internal_name, internal_comment — поля, которые видит только админ.
2. participations.confirmed_at — участник подтвердил участие по напоминанию.
3. questionnaires.event_id — анкета записи может быть своя у мероприятия.
4. reminders.at_time, days_before, confirm — напоминание в заданное время и просьба
   подтвердить участие; hours_before становится необязательным.
5. reminder_rules — напоминания по умолчанию для типа мероприятия.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-01 10:00:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('participants') as batch:
        batch.add_column(sa.Column('internal_name', sa.String(length=100), nullable=False,
                                   server_default=''))
        batch.add_column(sa.Column('internal_comment', sa.Text(), nullable=False,
                                   server_default=''))
    with op.batch_alter_table('participations') as batch:
        batch.add_column(sa.Column('confirmed_at', sa.DateTime(timezone=True), nullable=True))
    with op.batch_alter_table('questionnaires') as batch:
        batch.add_column(sa.Column('event_id', sa.Integer(), nullable=True))
        batch.create_foreign_key('fk_questionnaires_event_id', 'events', ['event_id'], ['id'],
                                 ondelete='CASCADE')
        batch.create_index('ix_questionnaires_event_id', ['event_id'])
    with op.batch_alter_table('reminders') as batch:
        batch.alter_column('hours_before', existing_type=sa.Float(), nullable=True)
        batch.add_column(sa.Column('at_time', sa.Time(), nullable=True))
        batch.add_column(sa.Column('days_before', sa.Integer(), nullable=True))
        batch.add_column(sa.Column('confirm', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_table(
        'reminder_rules',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('event_type_id', sa.Integer(), nullable=False),
        sa.Column('hours_before', sa.Float(), nullable=True),
        sa.Column('at_time', sa.Time(), nullable=True),
        sa.Column('days_before', sa.Integer(), nullable=True),
        sa.Column('text', sa.Text(), nullable=False),
        sa.Column('confirm', sa.Boolean(), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False),
        sa.Column('order', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(['event_type_id'], ['event_types.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_reminder_rules_event_type_id'), 'reminder_rules', ['event_type_id'],
                    unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_reminder_rules_event_type_id'), table_name='reminder_rules')
    op.drop_table('reminder_rules')
    with op.batch_alter_table('reminders') as batch:
        batch.drop_column('confirm')
        batch.drop_column('days_before')
        batch.drop_column('at_time')
        batch.alter_column('hours_before', existing_type=sa.Float(), nullable=False)
    with op.batch_alter_table('questionnaires') as batch:
        batch.drop_index('ix_questionnaires_event_id')
        batch.drop_constraint('fk_questionnaires_event_id', type_='foreignkey')
        batch.drop_column('event_id')
    with op.batch_alter_table('participations') as batch:
        batch.drop_column('confirmed_at')
    with op.batch_alter_table('participants') as batch:
        batch.drop_column('internal_comment')
        batch.drop_column('internal_name')
