"""Photo-first and free-text purchases tested without live providers."""

import asyncio
import os

import httpx
import pytest
from aiogram import Bot
from aiogram.methods import SendDocument, SendMessage
from pydantic import SecretStr
from test_accounts import database
from test_navigation import Session, callback, update
from test_telegram import FakeRecognizer, photo_update

from ingredia.accounts.models import AccessDenied, Conflict
from ingredia.adapters.ai.groq import GroqRecognizer
from ingredia.adapters.telegram import create_dispatcher
from ingredia.adapters.telegram.menu import keyboard
from ingredia.recognition.service import PhotoTrial


class TextRecognizer:
    """Return a known candidate list and count provider calls."""

    def __init__(self, result):
        """Inject a deterministic synthetic result."""
        self.result = result
        self.calls = 0

    async def recognize_text(self, text):
        """Extract synthetic products without a network request."""
        self.calls += 1
        return self.result


def test_photo_purchase_preview_confirm_and_replay(jpeg, recognition):
    """A photo shows human cards and saves only after an owner confirmation."""

    async def run():
        async with database() as (service, _):
            session = Session(jpeg)
            bot = Bot("123456:TEST", session=session)
            dispatcher = create_dispatcher(
                PhotoTrial(FakeRecognizer(recognition), None, 0), service
            )
            await dispatcher.feed_update(bot, photo_update())
            assert not any(isinstance(method, SendDocument) for method in session.methods)
            assert await service.inventory(1) == []
            messages = [method for method in session.methods if isinstance(method, SendMessage)]
            assert any("Проверьте покупки" in method.text for method in messages)
            assert any("Молоко" in method.text and "2 × 1 л" in method.text for method in messages)
            token = messages[-1].reply_markup.inline_keyboard[0][0].callback_data
            await dispatcher.feed_update(bot, callback(2, token))
            assert await service.inventory(1) == []
            await dispatcher.feed_update(bot, callback(1, token, 101))
            stock = await service.inventory(1)
            assert len(stock) == 1 and stock[0].quantity == 2 and stock[0].unit == "l"
            await dispatcher.feed_update(bot, callback(1, token, 102))
            assert len(await service.inventory(1)) == 1

    asyncio.run(run())


def test_free_text_cancel_and_replacement(recognition):
    """Natural text creates a preview; cancellation and replacement prevent stale writes."""

    async def run():
        async with database() as (service, _):
            session = Session(b"")
            bot = Bot("123456:TEST", session=session)
            text = TextRecognizer(recognition)
            dispatcher = create_dispatcher(
                PhotoTrial(FakeRecognizer(recognition), None, 0, text_recognizer=text),
                service,
            )
            await dispatcher.feed_update(bot, update(1, "Купил два литра молока"))
            old = session.methods[-1].reply_markup.inline_keyboard[0][0].callback_data
            await dispatcher.feed_update(bot, update(1, "Купил две пачки молока по литру", 2))
            cancel = session.methods[-1].reply_markup.inline_keyboard[1][0].callback_data
            await dispatcher.feed_update(bot, callback(1, old))
            assert await service.inventory(1) == []
            await dispatcher.feed_update(bot, callback(1, cancel, 101))
            assert await service.inventory(1) == []
            assert text.calls == 2

    asyncio.run(run())


@pytest.mark.parametrize("postgres", [False, True])
def test_purchase_atomic_access_and_restart(recognition, postgres):
    """Persistent previews survive service recreation and enforce access and transaction limits."""
    if postgres and not os.getenv("TEST_DATABASE_URL"):
        pytest.skip("PostgreSQL not configured")
    url = os.environ["TEST_DATABASE_URL"] if postgres else "sqlite+aiosqlite:///:memory:"

    async def run():
        async with database(url) as (service, sessions):
            await service.register(1, "Owner")
            await service.register(2, "Other")
            preview = await service.preview_purchase(1, "one", recognition)
            from ingredia.accounts.service import AccountService

            fresh = AccountService(sessions, frozenset({99}))
            with pytest.raises(AccessDenied):
                await fresh.decide_purchase(2, str(preview.id), True)
            assert await fresh.decide_purchase(1, str(preview.id), True) == 1
            with pytest.raises(Conflict):
                await fresh.decide_purchase(1, str(preview.id), True)
            assert len(await fresh.inventory(1)) == 1

    asyncio.run(run())


def test_unnamed_purchase_cannot_be_saved(recognition):
    """Не сохранять полностью нераспознанный продукт под выдуманным названием.

    Args:
        recognition: Подготовленный результат распознавания.
    """
    unclear = recognition.model_copy(deep=True)
    unclear.products[0].name = None
    unclear.products[0].needs_clarification = True
    unclear.products[0].clarification_question = "Что в белой упаковке?"

    async def run():
        async with database() as (service, _):
            await service.register(1, "Owner")
            draft = await service.preview_purchase(1, "unclear", unclear)
            with pytest.raises(Conflict):
                await service.decide_purchase(1, str(draft.id), True)
            assert await service.inventory(1) == []

    asyncio.run(run())


def test_free_text_uses_selected_free_model(recognition):
    """Validate the free text model payload and structured output contract."""

    async def run():
        async def respond(request):
            import json

            payload = json.loads(request.content)
            assert payload["model"] == "qwen/qwen3.8-27b"
            assert payload["messages"][1]["content"] == "Купил два литра молока"
            assert "tools" not in payload
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {"content": recognition.model_dump_json()},
                            "finish_reason": "stop",
                        }
                    ]
                },
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            recognizer = GroqRecognizer(client, SecretStr("fake-key"))
            assert await recognizer.recognize_text("Купил два литра молока") == recognition

    asyncio.run(run())


def test_menu_has_icons_with_text_labels():
    """Icons accompany descriptive button labels instead of replacing them."""
    labels = [button.text for row in keyboard().keyboard for button in row]
    assert "🛒 Добавить покупки" in labels
    assert "🧊 Мой холодильник" in labels
    assert all(len(label.split()) >= 2 for label in labels)


def test_single_add_button_and_obsolete_plain_callback(jpeg, recognition):
    """Показать одно подтверждение добавления и безопасно обработать прежнюю кнопку.

    Args:
        jpeg: Синтетическая фотография для fake Telegram.
        recognition: Подготовленный результат распознавания молока.
    """
    from aiogram.methods import AnswerCallbackQuery

    async def run():
        async with database() as (accounts, _):
            await accounts.register(1, "Owner")
            session = Session(jpeg)
            bot = Bot("123456:TEST", session=session)
            dispatcher = create_dispatcher(
                PhotoTrial(FakeRecognizer(recognition), None, 0), accounts
            )
            try:
                await dispatcher.feed_update(bot, photo_update())
                confirmation = [
                    method for method in session.methods if isinstance(method, SendMessage)
                ][-1]
                buttons = [
                    button for row in confirmation.reply_markup.inline_keyboard for button in row
                ]
                assert [button.text for button in buttons] == [
                    "✅ Добавить",
                    "❌ Отмена",
                    "🏠 Меню",
                ]
                buy = buttons[0].callback_data
                assert buy.startswith("buy:")
                assert not any(
                    (button.callback_data or "").startswith("plain:") for button in buttons
                )
                await dispatcher.feed_update(bot, callback(1, buy.replace("buy:", "plain:", 1)))
                assert isinstance(session.methods[-1], AnswerCallbackQuery)
                assert "Нажмите «Добавить»" in session.methods[-1].text
                assert await accounts.inventory(1) == []
                await dispatcher.feed_update(bot, callback(1, buy, 101))
                rows = await accounts.inventory(1)
                assert len(rows) == 1 and rows[0].expiry_source == "estimated"
                assert rows[0].expiry is not None
            finally:
                await bot.session.close()

    asyncio.run(run())


def test_optional_question_does_not_block_named_product(jpeg, recognition):
    """Разрешить сохранить название и неизвестное количество без ответа на вопрос.

    Args:
        jpeg: Синтетическая фотография для fake Telegram.
        recognition: Подготовленный результат распознавания молока.
    """
    unclear = recognition.model_copy(deep=True)
    product = unclear.products[0]
    product.package_count = None
    product.quantity_per_package = None
    product.needs_clarification = True
    product.clarification_question = "Какой объём упаковки?"
    unknown = recognition.products[0].model_copy(
        update={
            "name": None,
            "needs_clarification": True,
            "clarification_question": "Что в упаковке?",
        }
    )
    unclear.products.insert(0, unknown)

    async def run():
        async with database() as (accounts, _):
            await accounts.register(1, "Owner")
            session = Session(jpeg)
            bot = Bot("123456:TEST", session=session)
            dispatcher = create_dispatcher(PhotoTrial(FakeRecognizer(unclear), None, 0), accounts)
            try:
                await dispatcher.feed_update(bot, photo_update())
                messages = [method for method in session.methods if isinstance(method, SendMessage)]
                assert any("Примерно до" in method.text for method in messages)
                assert any("Можно уточнить" in method.text for method in messages)
                assert any(
                    "Продукт не определён — не будет добавлен" in method.text for method in messages
                )
                assert any("Без названия: 1 поз." in method.text for method in messages)
                assert not any("Нужно уточнение" in method.text for method in messages)
                button = messages[-1].reply_markup.inline_keyboard[0][0]
                assert button.text == "✅ Добавить"
                await dispatcher.feed_update(bot, callback(1, button.callback_data))
                rows = await accounts.inventory(1)
                assert len(rows) == 1 and rows[0].name == "Молоко"
                assert rows[0].quantity is None and rows[0].unit is None
                assert rows[0].expiry_source == "estimated" and rows[0].expiry is not None
            finally:
                await bot.session.close()

    asyncio.run(run())


@pytest.mark.parametrize("postgres", [False, True])
def test_partial_purchase_keeps_original_estimate_indices(recognition, postgres):
    """Пропустить неназванную позицию, сохранив исходную оценку следующей партии.

    Args:
        recognition: Подготовленные наблюдения продуктов.
        postgres: Использовать изолированную схему PostgreSQL вместо SQLite.
    """
    from datetime import timedelta

    from ingredia.accounts.service import AccountService
    from ingredia.clock import current_date

    if postgres and not os.getenv("TEST_DATABASE_URL"):
        pytest.skip("PostgreSQL not configured")
    url = os.environ["TEST_DATABASE_URL"] if postgres else "sqlite+aiosqlite:///:memory:"
    unknown = recognition.products[0].model_copy(
        update={
            "name": None,
            "needs_clarification": True,
            "clarification_question": "Что в упаковке?",
        }
    )
    known = recognition.products[0].model_copy(
        update={"needs_clarification": True, "clarification_question": "Уточните марку при желании"}
    )
    result = recognition.model_copy(update={"products": [unknown, known]})

    async def run():
        async with database(url) as (accounts, sessions):
            await accounts.register(1, "Owner")
            before = AccountService(
                sessions, frozenset(), today=lambda: current_date() - timedelta(days=2)
            )
            draft = await before.preview_purchase(1, "mixed", result)
            assert draft.estimates[0] is None
            expected = draft.estimates[1].expiry
            assert await accounts.decide_purchase(1, str(draft.id), True) == 1
            rows = await accounts.inventory(1)
            assert len(rows) == 1 and rows[0].name == "Молоко"
            assert rows[0].expiry == expected

    asyncio.run(run())
