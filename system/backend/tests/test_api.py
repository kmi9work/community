import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select

from app import db
from app.models import Answer, Broadcast, Participation
from tests.conftest import User
from tests.test_bot import make_event, q

H = {"X-Requested-With": "fetch"}


@pytest.fixture()
def client(engine, tg):
    from app.main import create_app

    with TestClient(create_app()) as c:
        yield c


@pytest.fixture()
def admin(client):
    r = client.post("/api/auth/login", json={"login": "admin", "password": "secret-pass"}, headers=H)
    assert r.status_code == 200, r.text
    return client


def test_login_required_and_csrf(client):
    assert client.get("/api/meta").status_code == 401
    assert client.post("/api/auth/login", json={"login": "admin", "password": "x"}, headers=H).status_code == 401
    assert client.post("/api/auth/login", json={"login": "admin", "password": "secret-pass"}).status_code == 403


def test_meta_and_lists(admin):
    meta = admin.get("/api/meta").json()["resources"]
    assert {"participants", "events", "broadcasts", "appeals", "roles"} <= set(meta)
    assert meta["participations"]["can_delete"] is True
    r = admin.get("/api/r/event_types", params={"sort": "order"}).json()
    assert [t["identifier"] for t in r["items"]][:2] == ["game", "lecture"]
    views = admin.get("/api/views").json()
    assert any(v["name"] == "Ошибки доставки" for v in views)


def test_event_lifecycle(admin, tg):
    types = admin.get("/api/r/event_types/options").json()
    game = [t for t in types if t["label"] == "Игры"][0]
    r = admin.post("/api/r/events", json={"title": "Игра", "event_type": game["id"], "date": "2099-01-10"}, headers=H)
    assert r.status_code == 200, r.text
    ev = r.json()
    assert ev["status"] == "planned"
    # список с фильтром предстоящих
    items = admin.get("/api/r/events", params={"f.when": "upcoming", "f.event_type": game["id"]}).json()["items"]
    assert [e["id"] for e in items] == [ev["id"]]
    # identifier не меняется
    t = admin.patch(f"/api/r/event_types/{game['id']}", json={"identifier": "zzz"}, headers=H)
    assert t.status_code == 422
    # афиша: размер любой, формат — только JPEG/PNG
    buf = io.BytesIO()
    Image.new("RGB", (100, 100)).save(buf, "GIF")
    r = admin.post(f"/api/events/{ev['id']}/poster", files={"file": ("a.gif", buf.getvalue(), "image/gif")},
                   headers=H)
    assert r.status_code == 422 and "JPEG" in r.json()["detail"]["message"]
    buf = io.BytesIO()
    Image.new("RGB", (100, 100)).save(buf, "JPEG")
    r = admin.post(f"/api/events/{ev['id']}/poster", files={"file": ("a.jpg", buf.getvalue(), "image/jpeg")},
                   headers=H)
    assert r.status_code == 200
    buf = io.BytesIO()
    Image.new("RGB", (1080, 1350)).save(buf, "JPEG")
    r = admin.post(f"/api/events/{ev['id']}/poster", files={"file": ("a.jpg", buf.getvalue(), "image/jpeg")},
                   headers=H)
    assert r.status_code == 200
    assert admin.get(r.json()["poster"]).status_code == 200
    # запись участника, затем дату меняет только перенос
    u = User(tg, "1001")
    u.register()
    u.press(f"ev:join:{ev['id']}")
    while tg.last().key == "27-form-question":
        b = [x for x in u.buttons() if x[0] in "qm"]
        if b and b[0].startswith("q:"):
            u.press(b[0])
        elif b:
            u.press(b[0])
            u.press("g:" + b[0].split(":")[1])
        else:
            u.text("ответ")
    r = admin.patch(f"/api/r/events/{ev['id']}", json={"date": "2099-01-11"}, headers=H)
    assert r.status_code == 422
    r = admin.post(f"/api/events/{ev['id']}/move", json={"date": "2099-01-11", "time": "19:00", "address": "Тверь",
                                                         "reason": "площадка"}, headers=H)
    assert r.status_code == 200 and r.json()["recipients"] == 1
    # заявка ждёт подтверждения: в списке для мастера её ещё нет
    page = admin.get(f"/api/events/{ev['id']}/master-list")
    assert page.status_code == 200 and "Иван Петров" not in page.text
    parts = admin.get("/api/r/participations", params={"f.event": ev["id"]}).json()["items"]
    assert len(parts) == 1 and parts[0]["status"] == "pending"
    # согласование в CRM — участнику уходит сообщение
    r = admin.patch(f"/api/r/participations/{parts[0]['id']}", json={"status": "registered"}, headers=H)
    assert r.status_code == 200 and r.json()["status"] == "registered" and r.json()["decided_at"]
    with db.session_scope() as s:
        bc = s.scalar(select(Broadcast).where(Broadcast.kind == "participation"))
        assert bc is not None and bc.payload["variant"] == "confirmed"
        assert bc.recipients_count == 1
    page = admin.get(f"/api/events/{ev['id']}/master-list")
    assert page.status_code == 200 and "Иван Петров" in page.text and "+79001234567" in page.text
    parts = admin.get("/api/r/participations", params={"f.event": ev["id"]}).json()["items"]
    assert len(parts) == 1 and parts[0]["starred"]
    roles = admin.get("/api/r/roles/options", params={"f.kind": "participant"}).json()
    r = admin.patch(f"/api/r/participations/{parts[0]['id']}", json={"role": roles[0]["id"], "attendance": "came"},
                    headers=H)
    assert r.status_code == 200 and r.json()["role"]["label"] == roles[0]["label"]
    org_roles = admin.get("/api/r/roles/options", params={"f.kind": "organizer"}).json()
    r = admin.patch(f"/api/r/participations/{parts[0]['id']}", json={"role": org_roles[0]["id"]}, headers=H)
    assert r.status_code == 422
    assert admin.post(f"/api/events/{ev['id']}/complete", headers=H).status_code == 200
    # выгрузка
    x = admin.get("/api/export/runs", params={"f.event": ev["id"]})
    assert x.status_code == 200 and x.headers["content-type"].startswith("application/vnd.openxml")


def test_admin_deletes_participation(admin, tg):
    ev = make_event(seats=1)
    u = User(tg, "1002")
    u.register()
    u.press(f"ev:join:{ev}")
    while tg.last().key == "27-form-question":
        b = [x for x in u.buttons() if x[0] in "qm"]
        if b and b[0].startswith("q:"):
            u.press(b[0])
        elif b:
            u.press(b[0])
            u.press("g:" + b[0].split(":")[1])
        else:
            u.text("ответ")
    assert admin.get(f"/api/r/events/{ev}").json()["registered"] == "0 / 1 (+1 ждут)"
    items = admin.get("/api/r/participations", params={"f.event": ev}).json()["items"]
    assert len(items) == 1
    pid = items[0]["id"]
    assert admin.delete(f"/api/r/participations/{pid}", headers=H).status_code == 200
    assert admin.get("/api/r/participations", params={"f.event": ev}).json()["items"] == []
    # место освободилось, ответы анкеты по мероприятию остались
    assert admin.get(f"/api/r/events/{ev}").json()["registered"] == "0 / 1"
    with db.session_scope() as s:
        assert s.get(Participation, pid) is None
        assert s.scalar(select(Answer).where(Answer.event_id == ev)) is not None
    assert admin.delete(f"/api/r/participations/{pid}", headers=H).status_code == 404


def test_broadcast_flow_api(admin, tg):
    u = User(tg, "1001")
    u.register()
    r = admin.post("/api/r/broadcasts", json={"kind": "text", "subject": "Привет", "text": "Текст",
                                              "recipient_mode": "all"}, headers=H)
    assert r.status_code == 200, r.text
    bid = r.json()["id"]
    p = admin.get(f"/api/broadcasts/{bid}/preview").json()
    assert p["recipients_count"] == 1
    # в карточке видно, что получит участник (текст бота, а не только поля)
    assert "Привет" in admin.get(f"/api/r/broadcasts/{bid}").json()["bot_text"]
    r = admin.post(f"/api/broadcasts/{bid}/test", headers=H)
    assert r.status_code == 422  # карточка администратора не привязана
    participant = admin.get("/api/r/participants").json()["items"][0]
    assert admin.patch("/api/auth/me", json={"participant_id": participant["id"]}, headers=H).status_code == 200
    assert admin.post(f"/api/broadcasts/{bid}/test", headers=H).status_code == 200
    assert admin.post(f"/api/broadcasts/{bid}/launch", headers=H).status_code == 200
    assert admin.patch(f"/api/r/broadcasts/{bid}", json={"subject": "x"}, headers=H).status_code == 422
    r = admin.post(f"/api/broadcasts/{bid}/cancel", json={"reason": ""}, headers=H)
    assert r.status_code == 422
    assert admin.post(f"/api/broadcasts/{bid}/cancel", json={"reason": "ошибка"}, headers=H).status_code == 200


def test_appeals_and_search(admin, tg):
    u = User(tg, "1001")
    u.register()
    u.text("Написать организатору")
    u.text("Вопрос про игру")
    items = admin.get("/api/r/appeals", params={"f.processed": "false"}).json()["items"]
    assert len(items) == 1 and items[0]["text"] == "Вопрос про игру"
    assert admin.get("/api/counters").json()["appeals_unread"] == 1
    admin.patch(f"/api/r/appeals/{items[0]['id']}", json={"processed": True, "comment": "ответили"}, headers=H)
    assert admin.get("/api/r/appeals", params={"f.processed": "false"}).json()["total"] == 0
    assert admin.get("/api/counters").json()["appeals_unread"] == 0
    found = admin.get("/api/r/participants", params={"q": "79001234567"}).json()
    assert found["total"] == 1


def test_consent_document_single_current(admin):
    r = admin.post("/api/r/consent_documents", json={"title": "Согласие", "version": "2027.01",
                                                     "url": "https://example.org/v2", "published_at": "2027-01-01",
                                                     "is_current": True}, headers=H)
    assert r.status_code == 200
    docs = admin.get("/api/r/consent_documents").json()["items"]
    assert sum(1 for d in docs if d["is_current"]) == 1


def test_healthz_and_metrics(client):
    assert client.get("/healthz").json()["ok"] is True
    assert client.get("/metrics").status_code == 200
    assert client.get("/metrics", headers={"X-Forwarded-For": "1.2.3.4"}).status_code == 404


def test_webhook_secret(client, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "telegram_webhook_secret", "s3")
    assert client.post("/webhook/telegram", json={"update_id": 1}).status_code == 403
    r = client.post("/webhook/telegram", json={"update_id": 1}, headers={"X-Telegram-Bot-Api-Secret-Token": "s3"})
    assert r.status_code == 200


def test_participant_columns_subscriptions_levels(admin, tg):
    """Новый участник подписан на «Игры» и «Лекции» уровня new — видно в колонках."""
    User(tg, "1001").register()
    row = admin.get("/api/r/participants").json()["items"][0]
    assert row["subscriptions"] == ["Игры", "Лекции"]
    assert row["levels"] == ["Посещение мероприятий"]
    assert row["activities"] == []
    new = [lv for lv in admin.get("/api/r/levels/options").json() if lv["label"] == "Посещение мероприятий"][0]
    assert admin.get("/api/r/participants", params={"f.level": new["id"]}).json()["total"] == 1


def test_internal_fields_and_admin_delete(admin, tg):
    """Внутренние имя и комментарий — только в админке; админ удаляет карточку."""
    from app.models import Participant

    User(tg, "1001").register()
    pid = admin.get("/api/r/participants").json()["items"][0]["id"]
    r = admin.patch(f"/api/r/participants/{pid}", json={"internal_name": "Ветеран", "internal_comment": "друг мастера"},
                    headers=H)
    assert r.status_code == 200, r.text
    assert r.json()["internal_name"] == "Ветеран" and r.json()["internal_comment"] == "друг мастера"
    # внутренние данные не подменяют имя в карточке и в боте
    assert r.json()["first_name"] == "Иван"

    r = admin.post(f"/api/participants/{pid}/delete", headers=H)
    assert r.status_code == 200 and r.json()["status"] == "deleted"
    row = admin.get(f"/api/r/participants/{pid}").json()
    assert row["first_name"] == "" and row["telegram_id"] is None and row["deleted_at"]
    assert row["internal_name"] == "" and row["internal_comment"] == ""
    with db.session_scope() as s:
        assert s.get(Participant, pid).status == "deleted"
    assert admin.post(f"/api/participants/{pid}/delete", headers=H).status_code == 422


def test_message_texts_catalog(admin):
    items = admin.get("/api/messages").json()["items"]
    keys = {m["key"] for m in items}
    assert {"09", "70", "71", "72", "83"} <= keys
    reminder = [m for m in items if m["key"] == "70"][0]
    assert reminder["title"] and reminder["blocks"]
    assert "event_title" in reminder["variables"] and "event_date" in reminder["variables"]


def test_default_reminders_and_event_questionnaire(admin):
    """Напоминания по умолчанию копируются в мероприятие; анкета записи — своя у мероприятия."""
    types = admin.get("/api/r/event_types/options").json()
    game = [t for t in types if t["label"] == "Игры"][0]
    r = admin.post("/api/r/reminder_rules", json={"event_type": game["id"], "at_time": "10:00", "days_before": 1,
                                                  "confirm": True}, headers=H)
    assert r.status_code == 200, r.text
    # два срока сразу — отказ
    assert admin.post("/api/r/reminder_rules", json={"event_type": game["id"], "at_time": "10:00",
                                                     "hours_before": 3}, headers=H).status_code == 422

    r = admin.post("/api/r/events", json={"title": "Игра", "event_type": game["id"], "date": "2099-01-10"}, headers=H)
    assert r.status_code == 200, r.text
    ev = r.json()
    rules = admin.get("/api/r/reminders", params={"f.event": ev["id"]}).json()["items"]
    assert len(rules) == 1
    assert rules[0]["at_time"] == "10:00:00" and rules[0]["days_before"] == 1 and rules[0]["confirm"] is True
    assert rules[0]["when"] == "в 10:00 накануне"
    assert rules[0]["bot_text"]  # текст бота по умолчанию виден в админке

    # общая анкета записи уже есть после наполнения
    assert admin.post("/api/r/questionnaires", json={"title": "Общая", "identifier": "reg_common",
                                                     "purpose": "registration"}, headers=H).status_code == 422
    # опрос можно выбрать в мероприятии: при записи он выдаётся вместо вопросов по типу
    r = admin.post("/api/r/questionnaires", json={"title": "Кейсы", "identifier": "keysy", "purpose": "survey"},
                   headers=H)
    assert r.status_code == 200, r.text
    sid = r.json()["id"]
    assert admin.patch(f"/api/r/events/{ev['id']}", json={"registration_questionnaire": sid},
                       headers=H).status_code == 200
    card = admin.get(f"/api/r/events/{ev['id']}").json()
    assert card["registration_questionnaire"] == {"id": sid, "label": "Кейсы"}
    # выбор снимается
    assert admin.patch(f"/api/r/events/{ev['id']}", json={"registration_questionnaire": None},
                       headers=H).status_code == 200
    assert admin.get(f"/api/r/events/{ev['id']}").json()["registration_questionnaire"] is None
