"""Purchase estimates and compact inventory behavior without live AI or Telegram."""

import asyncio
import os
from datetime import date, timedelta

import pytest
from aiogram import Bot
from aiogram.methods import EditMessageText, SendRichMessage
from test_accounts import database
from test_navigation import Session, callback, rich_buttons, update, visible_text
from test_telegram import FakeRecognizer, photo_update

from ingredia.accounts.expiry import estimate_expiry
from ingredia.accounts.models import AccessDenied, BatchInput
from ingredia.adapters.telegram import create_dispatcher
from ingredia.adapters.telegram.models import PhotoJob
from ingredia.adapters.telegram.views import stock_card
from ingredia.clock import current_date
from ingredia.recognition.errors import FailureCode, RecognitionFailure
from ingredia.recognition.service import PhotoTrial


@pytest.mark.parametrize("postgres", [False, True])
def test_purchase_estimates_and_explicit_dates_are_saved_automatically(recognition, postgres):
    """Сохранить автоматические оценки без замены явных дат.

    Args:
        recognition: Синтетический результат распознавания покупки.
        postgres: Использовать изолированную схему PostgreSQL вместо SQLite.
    """
    if postgres and not os.getenv("TEST_DATABASE_URL"):
        pytest.skip("PostgreSQL not configured")
    url = os.environ["TEST_DATABASE_URL"] if postgres else "sqlite+aiosqlite:///:memory:"

    async def run():
        async with database(url) as (service, _):
            await service.register(1, "Owner")
            draft = await service.preview_purchase(1, "estimate", recognition)
            assert (await service.inventory(1)) == []
            estimate = draft.estimates[0]
            assert estimate.expiry == current_date() + timedelta(days=7)
            repeated = await service.preview_purchase(1, "estimate", recognition)
            assert repeated == draft
            await service.decide_purchase(1, str(draft.id), True)
            item = (await service.inventory(1))[0]
            assert item.expiry == estimate.expiry and item.expiry_source == "estimated"
            assert item.expiry_estimate.source.startswith("https://food.unl.edu/")
            assert "Примерно до" in stock_card(item) and "4 °C" in stock_card(item)
            explicit = recognition.model_copy(deep=True)
            explicit.products[0].expiry_date = current_date() + timedelta(days=2)
            explicit.products[0].expiry_evidence = "Синтетическая маркировка"
            labeled = await service.preview_purchase(1, "labeled", explicit)
            assert labeled.estimates == [None]
            await service.decide_purchase(1, str(labeled.id), True)
            labeled_stock = await service.stock_item(
                1,
                next(
                    row.id for row in await service.inventory(1) if row.expiry_source == "confirmed"
                ),
            )
            assert labeled_stock.expiry == explicit.products[0].expiry_date
            assert labeled_stock.expiry_estimate is None
            repeated_purchase = await service.preview_purchase(1, "next", recognition)
            await service.decide_purchase(1, str(repeated_purchase.id), True)
            rows = await service.inventory(1)
            assert sum(row.expiry_source == "estimated" for row in rows) == 2
            assert all(row.expiry is not None for row in rows)

    asyncio.run(run())


@pytest.mark.parametrize(
    "name", ["Молоко сгущённое", "Салат с яйцом", "Курица копчёная", "Неизвестный соус"]
)
def test_processed_products_do_not_reuse_raw_product_rule(recognition, name):
    """Не применять правило сырого продукта к готовому или обработанному блюду.

    Args:
        recognition: Синтетический результат распознавания покупки.
        name: Название обработанного продукта для проверки правила.
    """
    item = recognition.products[0].model_copy(update={"name": name})
    estimate = estimate_expiry(item, date(2026, 10, 30))
    if "сгущ" in name:
        assert estimate is not None and estimate.rule_id == "condensed-milk"
    else:
        assert estimate is None


def test_compact_fridge_edit_navigation_and_owner_cards(recognition):
    """Six product selectors replace long lists, refresh edits and foreign cards stay hidden."""

    async def run():
        async with database() as (service, _):
            await service.register(1, "Owner")
            await service.register(2, "Other")
            for i in range(7):
                await service.add(
                    1, str(i), BatchInput(name=f"Продукт {i}", quantity=2, unit="pcs")
                )
            page = await service.stock_page(1)
            assert page.total == 7 and len(page.items) == 6 and page.has_next
            assert len((await service.stock_page(1, 1)).items) == 1
            session = Session(b"")
            bot = Bot("123456:TEST", session=session)
            dispatcher = create_dispatcher(PhotoTrial(FakeRecognizer(recognition), None), service)
            await dispatcher.feed_update(bot, update(1, "Мой холодильник"))
            screen = session.methods[-1]
            assert isinstance(screen, SendRichMessage)
            assert "Сортировка по сроку годности" in visible_text(screen)
            products = [
                button
                for button in rich_buttons(screen)
                if button.callback_data.startswith("stock:")
            ]
            assert len(products) == 6
            await dispatcher.feed_update(bot, callback(2, products[0].callback_data))
            assert not isinstance(session.methods[-1], EditMessageText)
            assert "недоступен" in session.methods[-1].text
            await dispatcher.feed_update(bot, callback(1, products[0].callback_data, 101))
            assert isinstance(session.methods[-1], EditMessageText)
            assert "Продукт 0" in visible_text(session.methods[-1])
            await dispatcher.feed_update(bot, callback(1, "fridge:1", 102))
            assert "Страница 2 из 2" in visible_text(session.methods[-1])
            assert isinstance(session.methods[-1], EditMessageText)
            with pytest.raises(AccessDenied):
                await service.stock_item(2, page.items[0].id)

    asyncio.run(run())


def test_photo_failure_logs_category_without_private_content(jpeg, caplog):
    """The observed logging gap is covered for the actual purchase handler path."""

    class FailingRecognizer:
        """Fail safely after receiving the prepared synthetic photograph."""

        async def recognize(self, photo):
            """Simulate an unavailable provider without making a request."""
            raise RecognitionFailure(FailureCode.INVALID_RESPONSE)

    async def run():
        async with database() as (service, _):
            bot = Bot("123456:TEST", session=Session(jpeg))
            dispatcher = create_dispatcher(PhotoTrial(FailingRecognizer(), None, 0), service)
            await dispatcher.feed_update(bot, photo_update())
            assert (
                "Purchase recognition failed: input=photo category=invalid_response" in caplog.text
            )

    asyncio.run(run())


def test_photo_sent_as_image_document_uses_the_same_purchase_flow(jpeg, recognition):
    """Sending a JPEG as a file is recognized instead of falling through to unsupported."""
    from aiogram.types import Document

    async def run():
        async with database() as (service, _):
            session = Session(jpeg)
            bot = Bot("123456:TEST", session=session)
            recognizer = FakeRecognizer(recognition)
            dispatcher = create_dispatcher(PhotoTrial(recognizer, None, 0), service)
            event = photo_update()
            document = Document(
                file_id="image-file",
                file_unique_id="document-unique",
                file_name="photo.jpg",
                mime_type="image/jpeg",
                file_size=len(jpeg),
            )
            event = event.model_copy(
                update={
                    "message": event.message.model_copy(
                        update={"photo": None, "document": document}
                    )
                }
            )
            assert PhotoJob.from_message(event.message).file_id == "image-file"
            await dispatcher.feed_update(bot, event)
            assert recognizer.calls == 1
            assert any(
                "Проверьте покупки" in getattr(method, "text", "") for method in session.methods
            )
            assert await service.inventory(1) == []

    asyncio.run(run())


@pytest.mark.parametrize(
    ("name", "rule_id", "days"),
    [
        ("Консервы мясные: говядина тушёная 300 г", "canned-meat", 730),
        ("Свинина тушёная в заводской банке", "canned-meat", 730),
        ("Оливки без косточки", "olives", 365),
        ("Маслины в рассоле", "olives", 365),
        ("Рыбные консервы в масле", "canned-fish", 730),
        ("Тушёнка открытая", "canned-meat", 3),
        ("Тушёнка не вскрытая", "canned-meat", 730),
        ("Невскрытая тушёнка", "canned-meat", 730),
        ("Молоко ультрапастеризованное", "uht-milk", 90),
        ("Ультрапастеризованное молоко открытое", "uht-milk", 7),
        ("Сыр Российский 45%", "cheese-unspecified", 7),
        ("Кефир 2,5%", "fermented-milk", 7),
        ("Говядина свежая", "fresh-beef", 3),
        ("Кукуруза консервированная", "canned-vegetables", 730),
        ("Готовая говядина тушёная", "cooked-meat", 3),
        ("Сгущённое молоко", "condensed-milk", 365),
        ("Сгущённое молоко открытое", "condensed-milk", 4),
        ("Творог", "cottage-cheese", 14),
        ("Творог вскрытый", "cottage-cheese", 7),
        ("Сыр твёрдый", "hard-cheese", 180),
        ("Сыр твёрдый открытый", "hard-cheese", 21),
        ("Сыр твёрдый тёртый", "cheese-unspecified", 7),
    ],
)
def test_expanded_expiry_rules_respect_processing_and_packaging(name, rule_id, days):
    """Сопоставить типичные покупки и учитывать явное вскрытие без нового AI-запроса.

    Args:
        name: Синтетическое название с признаком обработки или состояния упаковки.
        rule_id: Ожидаемое конкретное правило.
        days: Ожидаемое справочное окно в днях.
    """
    from ingredia.accounts.expiry import estimate_name

    estimate = estimate_name(name, date(2026, 12, 4))
    assert estimate is not None and estimate.rule_id == rule_id and estimate.days == days
    assert estimate.expiry == date(2026, 12, 4) + timedelta(days=days)


@pytest.mark.parametrize("name", ["Сельдь в масле пресервы", "Курица копчёная", "Неизвестный соус"])
def test_unsupported_preserves_are_not_assigned_canned_or_raw_expiry(name):
    """Не считать охлаждённые пресервы стерилизованной консервой.

    Args:
        name: Неоднозначное или неподдержанное название.
    """
    from ingredia.accounts.expiry import estimate_name

    assert estimate_name(name, current_date()) is None


@pytest.mark.parametrize("postgres", [False, True])
def test_catalog_upgrade_revisits_only_missing_unavailable_dates(postgres):
    """Пересчёт старого отказа сохраняет точные даты, старые оценки и чужие продукты.

    Args:
        postgres: Выполнить транзакционные проверки в настоящей изолированной схеме PostgreSQL.
    """
    from sqlalchemy import select

    from ingredia.accounts.expiry import RULES_VERSION
    from ingredia.storage.models import Batch

    if postgres and not os.getenv("TEST_DATABASE_URL"):
        pytest.skip("PostgreSQL не настроен")
    url = os.environ["TEST_DATABASE_URL"] if postgres else "sqlite+aiosqlite:///:memory:"

    async def run():
        """Проверить обновление версии справочника без повторного сдвига дат."""
        async with database(url) as (service, sessions):
            owner = await service.register(1, "Owner")
            other = await service.register(2, "Other")
            reference = current_date() - timedelta(days=10)
            exact = current_date() + timedelta(days=12)
            async with sessions.begin() as session:
                rows = [
                    Batch(
                        owner_id=owner.id,
                        event_key="old-can",
                        name="Тушёнка",
                        expiry=None,
                        expiry_source="unavailable",
                        added_on=reference,
                        expiry_rules_version=2,
                    ),
                    Batch(
                        owner_id=owner.id,
                        event_key="exact",
                        name="Тушёнка",
                        expiry=exact,
                        expiry_source="user",
                        added_on=reference,
                        expiry_rules_version=2,
                    ),
                    Batch(
                        owner_id=owner.id,
                        event_key="declined",
                        name="Тушёнка",
                        expiry=None,
                        expiry_source="declined",
                        expiry_rules_version=0,
                    ),
                    Batch(
                        owner_id=owner.id,
                        event_key="still-unknown",
                        name="Неизвестный соус",
                        expiry=None,
                        expiry_source="unavailable",
                        added_on=reference,
                        expiry_rules_version=2,
                    ),
                    Batch(
                        owner_id=other.id,
                        event_key="foreign-can",
                        name="Тушёнка",
                        expiry=None,
                        expiry_source="unavailable",
                        added_on=reference,
                        expiry_rules_version=2,
                    ),
                ]
                session.add_all(rows)
            first = await service.stock_page(1)
            by_name = {item.id: item for item in first.items}
            assert by_name[rows[0].id].expiry == reference + timedelta(days=730)
            assert by_name[rows[1].id].expiry == exact
            assert by_name[rows[2].id].expiry is None
            assert by_name[rows[3].id].expiry is None
            versions = {item.id: item.version for item in first.items}
            assert {
                item.id: item.version for item in (await service.stock_page(1)).items
            } == versions
            async with sessions() as session:
                loaded = {item.event_key: item for item in await session.scalars(select(Batch))}
                assert loaded["old-can"].expiry_rules_version == RULES_VERSION
                assert loaded["still-unknown"].expiry_rules_version == RULES_VERSION
                assert loaded["declined"].expiry_rules_version == 0
                assert loaded["foreign-can"].expiry is None and loaded["foreign-can"].version == 1

    asyncio.run(run())


def test_long_storage_estimates_show_year_in_compact_inventory():
    """Долгий срок не выглядит ближайшей датой из-за скрытого года."""
    from ingredia.accounts.models import BatchView
    from ingredia.adapters.telegram.views import stock_expiry_text

    future = current_date().replace(year=current_date().year + 1, month=12, day=4)
    item = BatchView(
        id="synthetic",
        name="Консервы",
        quantity=None,
        unit=None,
        expiry=future,
        expiry_source="estimated",
    )
    assert str(future.year) in stock_expiry_text(item)
