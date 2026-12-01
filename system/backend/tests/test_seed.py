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


def _survey(identifier: str) -> Questionnaire | None:
    with db.session_scope() as s:
        return s.scalar(select(Questionnaire).where(Questionnaire.identifier == identifier))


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
    finally:
        settings.personal_docs_dir = FIXTURES


def test_questions_file_without_event_type_is_survey(engine, tmp_path):
    """Файл, имя которого не совпадает с типом мероприятия, — отдельный опрос."""
    docs = tmp_path / "personal_docs"
    shutil.copytree(FIXTURES, docs)
    settings.personal_docs_dir = docs
    try:
        with db.session_scope() as s:
            seed(s)
        (docs / "questions" / "keysy.md").write_text(
            "# Кейсы\n"
            "Ваш пол (выбор одного варианта)\n- Мужской\n- Женский\n"
            "У вас есть кейс? (выбор одного варианта)\n- Да\n- Нет\n"
            "Какую Вы занимаете должность?\n(Поле для ввода текста)\n",
            encoding="utf-8",
        )
        with db.session_scope() as s:
            seed(s)
        survey = _survey("keysy")
        assert survey is not None
        assert survey.purpose == "survey" and survey.title == "Кейсы" and survey.is_active
        with db.session_scope() as s:
            questions = {q.text: (q.answer_type, [o.text for o in q.options])
                         for q in s.scalars(select(Question).where(Question.questionnaire_id == survey.id))}
        assert sorted(questions) == ["Ваш пол", "Какую Вы занимаете должность?", "У вас есть кейс?"]
        assert questions["Ваш пол"] == ("single", ["Мужской", "Женский"])
        assert questions["Какую Вы занимаете должность?"] == ("open", [])
        # в анкете записи файл опроса ничего не меняет
        assert "У вас есть кейс?" not in _questions()

        # повторный запуск не дублирует вопросы и не переименовывает опрос
        with db.session_scope() as s:
            saved = s.get(Questionnaire, survey.id)
            assert saved is not None
            saved.title = "Кейсы (правка админки)"
        with db.session_scope() as s:
            seed(s)
        again = _survey("keysy")
        assert again is not None and again.title == "Кейсы (правка админки)"
        with db.session_scope() as s:
            assert len(list(s.scalars(select(Question).where(Question.questionnaire_id == survey.id)))) == 3
    finally:
        settings.personal_docs_dir = FIXTURES
