"""Проверки обратной связи без запросов к Telegram и облачным моделям."""

import asyncio
import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from aiogram import Bot
from aiogram.methods import GetFile, SendMessage
from pydantic import ValidationError
from sqlalchemy import event
from sqlalchemy import update as sql_update
from sqlalchemy.exc import SQLAlchemyError
from test_accounts import database
from test_admin_menu import button, last_message
from test_navigation import Session, callback, update
from test_telegram import FakeRecognizer, photo_update

from ingredia.accounts.models import AccessDenied
from ingredia.accounts.service import AccountService
from ingredia.adapters.telegram import create_dispatcher
from ingredia.adapters.telegram.feedback_views import FeedbackReply
from ingredia.adapters.telegram.menu import Menu
from ingredia.adapters.telegram_admin.feedback_views import feedback_card, inbox_keyboard
from ingredia.adapters.telegram_admin.menu import AdminMenu
from ingredia.adapters.telegram_admin.router import create_admin_dispatcher
from ingredia.feedback.models import FeedbackExpired, FeedbackInput, FeedbackRateLimited
from ingredia.feedback.service import FeedbackService
from ingredia.recognition.service import PhotoTrial
from ingredia.storage.models import Account, FeedbackMessage, FeedbackSession


class TextRecognizer:
    """Считать обращения к текстовому AI, возвращая только синтетические покупки."""

    def __init__(self, result):
        """Сохранить синтетический ответ.

        Args:
            result: Наблюдение покупок для обычных сообщений вне обратной связи.
        """
        self.result = result
        self.calls = 0

    async def recognize_text(self, text):
        """Подсчитать вызов без передачи данных внешнему провайдеру.

        Args:
            text: Входная строка для распознавания.

        Returns:
            Заранее заданное синтетическое наблюдение.
        """
        self.calls += 1
        return self.result


def test_feedback_survives_restart_skips_ai_and_is_readable_only_by_admin(recognition):
    """Сохранить обращение один раз и показать администратору экранированную карточку.

    Args:
        recognition: Синтетический ответ модели, которая не должна вызываться для обращения.
    """

    async def run():
        """Пройти пользовательский и административный диалоги через fake Telegram."""
        async with database() as (service, sessions):
            transport = Session(b"")
            bot = Bot("123456:TEST", session=transport)
            photo = FakeRecognizer(recognition)
            text = TextRecognizer(recognition)
            trial = PhotoTrial(photo, None, cooldown_seconds=0, text_recognizer=text)
            dispatcher = create_dispatcher(trial, service)
            await dispatcher.feed_update(bot, update(1, "/start"))
            await dispatcher.feed_update(bot, update(1, Menu.HELP, 2))
            assert button(last_message(transport), "Обратная связь") == "feedback:start"
            await dispatcher.feed_update(bot, callback(1, "feedback:start"))
            assert "Администратор" in last_message(transport).text
            await dispatcher.feed_update(bot, photo_update())
            assert last_message(transport).text == FeedbackReply.TEXT_ONLY
            assert not any(isinstance(method, GetFile) for method in transport.methods)
            restarted = AccountService(sessions, frozenset({99}))
            dispatcher = create_dispatcher(trial, restarted)
            message = update(1, "<b>Синтетическое обращение & предложение</b>", 12)
            await dispatcher.feed_update(bot, message)
            await dispatcher.feed_update(bot, message)
            assert last_message(transport).text == FeedbackReply.SENT
            assert photo.calls == text.calls == 0
            assert await service.inventory(1) == []
            admins = create_admin_dispatcher(restarted, frozenset({99}))
            await admins.feed_update(bot, update(99, "/start", 20))
            assert AdminMenu.FEEDBACK in [
                item.text for row in last_message(transport).reply_markup.keyboard for item in row
            ]
            await admins.feed_update(bot, update(99, AdminMenu.FEEDBACK, 21))
            listing = last_message(transport)
            assert "Всего: 1" in listing.text
            open_action = button(listing, "Читать")
            await admins.feed_update(bot, callback(99, open_action, 200))
            detail = last_message(transport)
            assert "&lt;b&gt;Синтетическое" in detail.text and "&amp;" in detail.text
            assert detail.link_preview_options.is_disabled
            await admins.feed_update(bot, callback(1, open_action, 201))
            assert transport.methods[-1].text == "Доступ запрещён."
            async with sessions.begin() as session:
                await session.execute(
                    sql_update(Account).where(Account.telegram_id == 99).values(blocked=True)
                )
            await admins.feed_update(bot, callback(99, open_action, 202))
            assert transport.methods[-1].text == "Доступ запрещён."
            await bot.session.close()

    asyncio.run(run())


def test_feedback_cancel_and_menu_restore_purchases(recognition):
    """Отмена и обычное меню завершают режим до обработки следующей покупки.

    Args:
        recognition: Синтетическая покупка для проверки возвращения обычного режима.
    """

    async def run():
        """Проверить отмену, выход через меню и отсутствие лишних обращений."""
        async with database() as (service, _):
            transport = Session(b"")
            bot = Bot("123456:TEST", session=transport)
            text = TextRecognizer(recognition)
            dispatcher = create_dispatcher(
                PhotoTrial(
                    FakeRecognizer(recognition), None, cooldown_seconds=0, text_recognizer=text
                ),
                service,
            )
            await dispatcher.feed_update(bot, update(1, "/start"))
            await dispatcher.feed_update(bot, callback(1, "feedback:start"))
            await dispatcher.feed_update(bot, callback(1, "feedback:cancel", 101))
            assert last_message(transport).text == FeedbackReply.CANCELLED
            await dispatcher.feed_update(bot, callback(1, "feedback:start", 102))
            await dispatcher.feed_update(bot, update(1, Menu.HOME, 5))
            assert not await service.feedback.accepts(1, "telegram:1:6")
            await dispatcher.feed_update(bot, update(1, "Синтетическая покупка", 6))
            assert text.calls == 1
            await service.register(99, "Admin")
            assert (await service.feedback.inbox(99)).total == 0
            await bot.session.close()

    asyncio.run(run())


@pytest.mark.parametrize("postgres", [False, True])
def test_feedback_limits_expiry_and_default_deny(postgres):
    """Ограничить повторы, частоту и права, сохранив режим после исправимой ошибки.

    Args:
        postgres: Использовать настоящую изолированную схему PostgreSQL вместо SQLite.
    """
    if postgres and not os.getenv("TEST_DATABASE_URL"):
        pytest.skip("PostgreSQL не настроен")
    url = os.environ["TEST_DATABASE_URL"] if postgres else "sqlite+aiosqlite:///:memory:"

    async def run():
        """Проверить транзакционные ограничения и закрытый административный доступ."""
        async with database(url) as (service, sessions):
            owner = await service.register(1, "Owner")
            await service.register(99, "Admin")
            await service.feedback.begin(1)
            first = await service.feedback.send(1, "one", FeedbackInput(text="Первое обращение"))
            assert (
                await service.feedback.send(1, "one", FeedbackInput(text="Повтор"))
            ).id == first.id
            await service.feedback.begin(1)
            with pytest.raises(FeedbackRateLimited):
                await service.feedback.send(1, "two", FeedbackInput(text="Второе"))
            async with sessions.begin() as session:
                await session.execute(
                    sql_update(FeedbackMessage).values(
                        created_at=datetime.now(UTC) - timedelta(minutes=2)
                    )
                )
            await service.feedback.send(1, "two", FeedbackInput(text="Второе"))
            assert (await service.feedback.inbox(99)).total == 2
            await service.feedback.begin(1)
            async with sessions.begin() as session:
                await session.execute(
                    sql_update(FeedbackSession).values(
                        expires_at=datetime.now(UTC) - timedelta(seconds=1)
                    )
                )
            with pytest.raises(FeedbackExpired):
                await service.feedback.send(1, "expired", FeedbackInput(text="Просроченный ввод"))
            with pytest.raises(AccessDenied):
                await service.feedback.inbox(1)
            with pytest.raises(AccessDenied):
                await FeedbackService(sessions, frozenset()).detail(99, first.id)
            with pytest.raises(AccessDenied):
                await service.feedback.detail(99, str(uuid4()))
            async with sessions.begin() as session:
                await session.execute(
                    sql_update(Account).where(Account.id == owner.id).values(blocked=True)
                )
            with pytest.raises(AccessDenied):
                await service.feedback.send(1, "blocked", FeedbackInput(text="Закрытый доступ"))

    asyncio.run(run())


def test_feedback_inbox_pagination_and_callback_bounds():
    """Постраничное чтение не теряет обращения и не вкладывает их текст в callback."""

    async def run():
        """Создать независимых авторов и проверить обе страницы inbox."""
        async with database() as (service, _):
            await service.register(99, "Admin")
            for actor in range(1, 8):
                await service.register(actor, f"Автор {actor}")
                await service.feedback.begin(actor)
                await service.feedback.send(
                    actor, "message", FeedbackInput(text=f"Обращение {actor}")
                )
            first = await service.feedback.inbox(99)
            last = await service.feedback.inbox(99, 999)
            assert len(first.items) == 6 and len(last.items) == 1 and last.page == 1
            assert len({item.id for item in first.items + last.items}) == 7
            for row in inbox_keyboard(first).inline_keyboard:
                assert all(len(item.callback_data.encode()) <= 64 for item in row)
            for item in first.items:
                assert item.text in feedback_card(item)

    asyncio.run(run())


@pytest.mark.parametrize("text", ["", "  ", "x" * 3001, "😀" * 1501])
def test_feedback_rejects_empty_or_oversized_text(text):
    """Отбросить пустой ввод и длину, превышающую бюджет карточки.

    Args:
        text: Синтетический недопустимый текст.
    """
    with pytest.raises(ValidationError):
        FeedbackInput(text=text)


def test_feedback_database_failure_never_confirms_or_calls_ai(recognition):
    """Откат БД сохраняет режим для повтора и не подтверждает несохранённый текст.

    Args:
        recognition: Синтетическое наблюдение модели, которая не должна вызываться.
    """

    async def run():
        """Воспроизвести сбой реальной транзакции через SQLAlchemy event."""
        async with database() as (service, sessions):
            transport = Session(b"")
            bot = Bot("123456:TEST", session=transport)
            text = TextRecognizer(recognition)
            dispatcher = create_dispatcher(
                PhotoTrial(FakeRecognizer(recognition), None, text_recognizer=text), service
            )
            await dispatcher.feed_update(bot, update(1, "/start"))
            await dispatcher.feed_update(bot, callback(1, "feedback:start"))
            engine = sessions.kw["bind"].sync_engine

            def fail(connection, cursor, statement, parameters, context, many):
                """Отклонить только вставку синтетического обращения.

                Args:
                    connection: Соединение тестовой БД.
                    cursor: Курсор драйвера.
                    statement: Подготовленный SQL-запрос.
                    parameters: Параметры запроса.
                    context: Контекст выполнения.
                    many: Признак пакетного запроса.
                """
                if statement.lower().startswith("insert into feedback_messages"):
                    raise SQLAlchemyError("Synthetic write failure")

            event.listen(engine, "before_cursor_execute", fail)
            message = update(1, "Синтетическое обращение", 12)
            try:
                await dispatcher.feed_update(bot, message)
                assert not any(
                    isinstance(method, SendMessage) and method.text == FeedbackReply.SENT
                    for method in transport.methods
                )
                assert await service.feedback.accepts(1, "telegram:1:12")
            finally:
                event.remove(engine, "before_cursor_execute", fail)
            await dispatcher.feed_update(bot, message)
            assert last_message(transport).text == FeedbackReply.SENT and text.calls == 0
            await bot.session.close()

    asyncio.run(run())


@pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="PostgreSQL не настроен")
def test_postgresql_feedback_concurrent_redelivery():
    """Конкурентные доставки одного события возвращают одну сохранённую запись."""

    async def run():
        """Проверить owner lock и уникальность на настоящем PostgreSQL."""
        async with database(os.environ["TEST_DATABASE_URL"]) as (service, _):
            await service.register(1, "Owner")
            await service.register(99, "Admin")
            await service.feedback.begin(1)
            results = await asyncio.gather(
                *(
                    service.feedback.send(1, "same", FeedbackInput(text="Одно обращение"))
                    for _ in range(3)
                )
            )
            assert len({item.id for item in results}) == 1
            assert (await service.feedback.inbox(99)).total == 1

    asyncio.run(run())


@pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="PostgreSQL не настроен")
def test_postgresql_feedback_and_expiry_migrations_preserve_existing_stock():
    """Применить реальные новые миграции к прежней схеме внутри изолированного PostgreSQL."""
    from importlib import import_module

    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import text

    from ingredia.accounts.models import BatchInput

    async def run():
        """Проверить миграционный путь 0005 → 0007 и сохранность существующей партии."""
        async with database(os.environ["TEST_DATABASE_URL"]) as (service, sessions):
            await service.register(1, "Owner")
            original = await service.add(1, "stock", BatchInput(name="Молоко"))
            async with sessions.kw["bind"].begin() as connection:

                def upgrade(sync_connection):
                    """Выполнить DDL только в случайной тестовой схеме.

                    Args:
                        sync_connection: Соединение с schema_translate_map тестового контекста.
                    """
                    from ingredia.storage.models import FeedbackMessage, FeedbackSession

                    FeedbackMessage.__table__.drop(sync_connection)
                    FeedbackSession.__table__.drop(sync_connection)
                    schema = sync_connection.get_execution_options()["schema_translate_map"][None]
                    sync_connection.execute(
                        text(f'ALTER TABLE "{schema}".batches DROP COLUMN expiry_rules_version')
                    )
                    sync_connection.execute(text(f'SET LOCAL search_path TO "{schema}"'))
                    with Operations.context(MigrationContext.configure(sync_connection)):
                        import_module("migrations.versions.0006_feedback").upgrade()
                        import_module("migrations.versions.0007_expiry_rules_version").upgrade()

                await connection.run_sync(upgrade)
            assert (await service.stock_item(1, original.id)).expiry == original.expiry
            await service.feedback.begin(1)
            saved = await service.feedback.send(
                1, "after-migration", FeedbackInput(text="Проверка миграции")
            )
            assert saved.text == "Проверка миграции"

    asyncio.run(run())
