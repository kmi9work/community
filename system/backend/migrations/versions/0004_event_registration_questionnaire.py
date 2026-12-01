"""опрос при записи выбирается в мероприятии

1. events.registration_questionnaire_id — какой опрос выдавать при записи на
   мероприятие; пусто — вопросы анкеты записи по типу мероприятия.
2. questionnaires.event_id — перенесён в мероприятие и удалён: привязка задаётся
   из карточки мероприятия.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-01 13:00:00.000000
"""
from alembic import op
import sqlalchemy as sa


revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('events') as batch:
        batch.add_column(sa.Column('registration_questionnaire_id', sa.Integer(), nullable=True))
        batch.create_foreign_key('fk_events_registration_questionnaire_id', 'questionnaires',
                                 ['registration_questionnaire_id'], ['id'], ondelete='SET NULL')
        batch.create_index('ix_events_registration_questionnaire_id', ['registration_questionnaire_id'])
    op.execute(
        "UPDATE events SET registration_questionnaire_id = ("
        "SELECT q.id FROM questionnaires q WHERE q.event_id = events.id ORDER BY q.id LIMIT 1)"
    )
    with op.batch_alter_table('questionnaires') as batch:
        batch.drop_index('ix_questionnaires_event_id')
        batch.drop_constraint('fk_questionnaires_event_id', type_='foreignkey')
        batch.drop_column('event_id')


def downgrade() -> None:
    with op.batch_alter_table('questionnaires') as batch:
        batch.add_column(sa.Column('event_id', sa.Integer(), nullable=True))
        batch.create_foreign_key('fk_questionnaires_event_id', 'events', ['event_id'], ['id'],
                                 ondelete='CASCADE')
        batch.create_index('ix_questionnaires_event_id', ['event_id'])
    op.execute(
        "UPDATE questionnaires SET event_id = ("
        "SELECT e.id FROM events e WHERE e.registration_questionnaire_id = questionnaires.id "
        "ORDER BY e.id LIMIT 1)"
    )
    with op.batch_alter_table('events') as batch:
        batch.drop_index('ix_events_registration_questionnaire_id')
        batch.drop_constraint('fk_events_registration_questionnaire_id', type_='foreignkey')
        batch.drop_column('registration_questionnaire_id')
