"""Наполнение из personal_docs/questions: новый файл типа догружается при старте."""
import shutil
from pathlib import Path

from sqlalchemy import select

from app import db
from app.config import settings
from app.models import EventType, Question, Questionnaire
from app.seed import seed

FIXTURES = Path(__file__).parent / "fixtures" / "personal_docs"


def _questions():
    with db.session_scope() as s:
        q = s.scalar(select(Questionnaire).where(Questionnaire.purpose == "registration",
                                                 Questionnaire.event_id.is_(None)))
        assert q is not None
        return {item.text: [t.identifier for t in item.event_types] for item in q.questions}


def test_new_questions_file_is_imported(engine, tmp_path):
    """Файл `questions/<identifier типа>.md`, добавленный после первого запуска, попадает в CRM."""
    docs = tmp_path / "personal_docs"
    shutil.copytree(FIXTURES, docs)
    settings.personal_docs_dir = docs
    try:
        with db.session_scope() as s:
            seed(s)
        before = _questions()
        assert "Ваш пол" in before

        # тип мероприятия, под который появится файл (в фикстуре его ещё нет)
        with db.session_scope() as s:
            game = s.scalar(select(EventType).where(EventType.identifier == "game"))
            assert game is not None
            s.add(EventType(name="Клуб Кейсы", identifier="cases_club", level_id=game.level_id, order=9))

        (docs / "questions" / "cases_club.md").write_text(
            "Ваш пол (выбор одного варианта)\n- Мужской\n- Женский\n"
            "Зачем Вы идёте на игру? (возможность выбрать до двух вариантов)\n- Совсем другой вариант\n"
            "У вас есть кейс? (выбор одного варианта)\n- Да\n- Нет\n",
            encoding="utf-8",
        )
        with db.session_scope() as s:
            seed(s)
        after = _questions()
        # одинаковый вопрос не дублируется — ему добавляется тип
        assert len(after) == len(before) + 1
        assert after["Ваш пол"] == ["game", "cases_club"]
        assert after["У вас есть кейс?"] == ["cases_club"]
        # вопрос с тем же текстом не дублируется: получает тип, варианты из админки остаются
        assert after["Зачем Вы идёте на игру?"] == ["game", "cases_club"]
        with db.session_scope() as s:
            q = s.scalar(select(Question).where(Question.text == "Зачем Вы идёте на игру?"))
            assert q is not None
            assert [o.text for o in q.options] == ["Люблю игры", "Азарт", "Знакомства"]

        # повторный запуск ничего не меняет
        with db.session_scope() as s:
            seed(s)
        assert _questions() == after

        # файл с несуществующим типом пропускается, наполнение не падает
        (docs / "questions" / "unknown.md").write_text("Вопрос? (выбор одного варианта)\n- Да\n", encoding="utf-8")
        with db.session_scope() as s:
            seed(s)
        assert _questions() == after
        with db.session_scope() as s:
            assert s.scalar(select(EventType).where(EventType.identifier == "unknown")) is None
    finally:
        settings.personal_docs_dir = FIXTURES
