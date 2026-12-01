"""Уведомления администраторам о действиях участников.

Получатели — участники, у которых отмечены признаки в карточке. Уведомления уходят
только в Телеграм (через очередь системной рассылки вида «уведомление»).
"""
from __future__ import annotations

from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import logs
from ..models import CHANNELS, PARTICIPATION_STATUS, Broadcast, Event, Level, Participant, Participation
from ..util import fmt_date, fmt_time

# категория -> (признак в карточке участника, название категории)
CATEGORIES: dict[str, tuple[str, str]] = {
    "bot_registration": ("notify_bot_registration", "Регистрация в боте"),
    "event_registration": ("notify_event_registration", "Регистрация на мероприятие"),
    "level_subscription": ("notify_level_subscription", "Подписка на уровни"),
}

# категория -> номер шаблона сообщения
TEMPLATES = {
    "bot_registration": "92",
    "event_registration": "93",
    "level_subscription": "94",
}


def category_label(category: str) -> str:
    return CATEGORIES[category][1]


def field_name(category: str) -> str:
    return CATEGORIES[category][0]


def recipients(session: Session, category: str) -> list[Participant]:
    """Получатели категории: активные участники с Телеграмом и отметкой в карточке."""
    column = getattr(Participant, field_name(category))
    return list(session.scalars(
        select(Participant)
        .where(
            Participant.status == "active",
            Participant.consent.is_(True),
            Participant.telegram_id.is_not(None),
            Participant.telegram_active.is_(True),
            column.is_(True),
        )
        .order_by(Participant.id)
    ))


def _display_name(participant: Participant) -> str:
    return participant.full_name or f"#{participant.id}"


def _notify(session: Session, category: str, subject: str, payload: dict) -> Optional[Broadcast]:
    people = recipients(session, category)
    if not people:
        return None
    b = Broadcast(
        kind="notification",
        subject=subject[:300],
        author_id=None,
        recipient_mode="selected",
        payload={"category": category, **payload},
        status="draft",
    )
    b.participants = people
    session.add(b)
    session.flush()
    from .broadcasts import launch

    result = launch(session, b, "system")
    logs.event("notification.created", broadcast_id=result.id, category=category,
               recipients=len(people), participant_id=payload.get("participant_id"))
    return result


def bot_registration(session: Session, participant: Participant, channel: str) -> Optional[Broadcast]:
    """Новая карточка участника после регистрации в боте."""
    return _notify(
        session,
        "bot_registration",
        f"Новый участник: {_display_name(participant)}",
        {
            "participant_id": participant.id,
            "name": _display_name(participant),
            "telegram_id": participant.telegram_id or "",
            "phone": participant.contact_phone,
            "channel": CHANNELS.get(channel, channel),
        },
    )


def event_registration(session: Session, part: Participation) -> Optional[Broadcast]:
    """Участник записался на мероприятие из бота."""
    participant = part.participant
    event: Event = part.event
    return _notify(
        session,
        "event_registration",
        f"Запись на мероприятие: {_display_name(participant)} — {event.title}",
        {
            "participant_id": participant.id,
            "name": _display_name(participant),
            "telegram_id": participant.telegram_id or "",
            "event_title": event.title,
            "event_date": fmt_date(event.date),
            "event_time": fmt_time(event.time),
            "status": PARTICIPATION_STATUS.get(part.status, part.status),
        },
    )


def level_subscription(session: Session, participant: Participant,
                       levels: list[Level]) -> Optional[Broadcast]:
    """Участник выбрал новые уровни участия в сообществе."""
    leveled = sorted(levels, key=lambda lv: (lv.order, lv.id))
    names = [lv.name for lv in leveled]
    if not names:
        return None
    return _notify(
        session,
        "level_subscription",
        f"Подписка на уровни: {_display_name(participant)} — {', '.join(names)}",
        {
            "participant_id": participant.id,
            "name": _display_name(participant),
            "telegram_id": participant.telegram_id or "",
            "levels": names,
        },
    )
