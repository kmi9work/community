"""Уведомления администраторам о действиях участников."""
from sqlalchemy import select

from app import db
from app.models import Broadcast, Delivery, Event, Participant
from app.services import broadcasts as bsvc
from app.services import delivery
from app.services import events as esvc
from tests.conftest import User
from tests.test_bot import make_event


def run_worker():
    for _ in range(5):
        if not delivery.process_queue(db.session_scope):
            break


def add_recipient(flag: str, telegram_id: str = "900", max_id: str | None = None) -> int:
    with db.session_scope() as s:
        p = Participant(
            first_name="Ольга", last_name="Руководитель",
            messenger_phone="+79000000001", contact_phone="+79000000001",
            telegram_id=telegram_id, telegram_active=True,
            max_id=max_id, max_active=bool(max_id),
            consent=True, status="active", **{flag: True},
        )
        s.add(p)
        s.flush()
        return p.id


def notifications() -> list[Broadcast]:
    with db.session_scope() as s:
        return list(s.scalars(select(Broadcast).where(Broadcast.kind == "notification")))


def test_bot_registration_notification_goes_to_telegram_only(user, tg, mx):
    recipient_id = add_recipient("notify_bot_registration", max_id="max-900")
    user.register("+79000000002")

    [b] = notifications()
    assert b.payload["category"] == "bot_registration"
    assert b.recipients_count == 1
    with db.session_scope() as s:
        rows = list(s.scalars(select(Delivery).where(Delivery.broadcast_id == b.id)))
    assert {(d.participant_id, d.channel) for d in rows} == {(recipient_id, "telegram")}

    run_worker()
    sent = [m for m in tg.sent() if m.key == "92-notification"]
    assert len(sent) == 1
    assert sent[0].text.startswith('Новый участник: <a href="tg://user?id=1001">Иван Петров</a>')
    assert "Пришёл из мессенджера: Телеграм" in sent[0].text


def test_event_registration_notification(user, tg):
    add_recipient("notify_event_registration")
    user.register("+79000000003")
    event_id = make_event(title="Зимняя игра")

    with db.session_scope() as s:
        participant = s.scalar(select(Participant).where(Participant.telegram_id == "1001"))
        event = s.get(Event, event_id)
        assert participant is not None and event is not None
        esvc.register_participant(s, participant, event, f"participant:{participant.id}")
        [b] = [x for x in s.scalars(select(Broadcast)) if x.kind == "notification"]
        text = bsvc.render_messages(s, b, "telegram")[0].text

    assert b.payload["category"] == "event_registration"
    assert 'Запись на мероприятие: <a href="tg://user?id=1001">Иван Петров</a>' in text
    assert "Мероприятие: Зимняя игра" in text
    assert "Статус записи: ждёт подтверждения" in text
    assert 'tg://user?id=1001' in text


def test_level_subscription_notification(user, tg):
    add_recipient("notify_level_subscription")
    user.register("+79000000004")
    user.text("О сообществе")
    user.press("int:start")
    level_buttons = [b for b in user.buttons() if b.startswith("int:level:")]
    user.press(level_buttons[1])
    user.press("int:save")

    with db.session_scope() as s:
        [b] = [x for x in s.scalars(select(Broadcast)) if x.kind == "notification"]
        text = bsvc.render_messages(s, b, "telegram")[0].text
        assert b.payload["category"] == "level_subscription"
    assert 'Подписка на уровни: <a href="tg://user?id=1001">Иван Петров</a>' in text
    assert "Уровни:" in text


def test_notification_flag_filter_and_column(engine):
    from app.api import crud, resources  # noqa: F401 — импорт наполняет реестр разделов

    add_recipient("notify_event_registration")
    with db.session_scope() as s:
        res = crud.get_resource("participants")
        page = crud.list_objects(s, res, {"f.notifications": "true"})
    assert page["total"] == 1
    assert page["items"][0]["notifications"] == ["регистрация на мероприятие"]


def test_admin_sets_notification_flags(engine):
    from fastapi.testclient import TestClient

    from app.main import create_app

    headers = {"X-Requested-With": "fetch"}
    participant_id = add_recipient("notify_bot_registration")
    with TestClient(create_app()) as client:
        r = client.post("/api/auth/login", json={"login": "admin", "password": "secret-pass"},
                        headers=headers)
        assert r.status_code == 200, r.text
        r = client.patch(f"/api/r/participants/{participant_id}",
                         json={"notify_event_registration": True}, headers=headers)
        assert r.status_code == 200, r.text
        row = r.json()
        assert row["notify_bot_registration"] is True
        assert row["notify_event_registration"] is True
        assert row["notify_level_subscription"] is False
        assert row["notifications"] == ["регистрация в боте", "регистрация на мероприятие"]
        page = client.get("/api/r/participants", params={"f.notifications": "true"}).json()
        assert [p["id"] for p in page["items"]] == [participant_id]
        page = client.get("/api/r/participants", params={"f.notifications": "false"}).json()
        assert page["total"] == 0
