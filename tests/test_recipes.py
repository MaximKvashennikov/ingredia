"""Recipes and favorites with real private persistence and fake cloud adapters."""

import asyncio
import json
import os
from datetime import date, timedelta

import httpx
import pytest
from aiogram import Bot
from aiogram.methods import EditMessageText, SendMessage
from pydantic import SecretStr, ValidationError
from test_accounts import database
from test_navigation import Session, callback, update
from test_provider_selection import settings
from test_telegram import FakeRecognizer

from ingredia.accounts.models import AccessDenied, BatchInput, BatchView
from ingredia.adapters.ai.factory import create_ai_adapters
from ingredia.adapters.telegram import create_dispatcher
from ingredia.recipes.availability import check_ingredient
from ingredia.recipes.models import Availability, Ingredient, RecipeSuggestions
from ingredia.recipes.service import RecipeService
from ingredia.recognition.errors import FailureCode, RecognitionFailure
from ingredia.recognition.policy import TrialAdmission
from ingredia.recognition.service import PhotoTrial


def suggestions():
    """Return one synthetic recipe with no unlisted pantry assumptions."""
    return RecipeSuggestions.model_validate(
        {
            "recipes": [
                {
                    "title": "Молоко с солью",
                    "servings": 1,
                    "minutes": 2,
                    "ingredients": [
                        {"name": "Молоко", "quantity": 200, "unit": "ml"},
                        {"name": "Соль", "quantity": 1, "unit": "g"},
                    ],
                    "steps": ["Налейте молоко в чашку.", "Добавьте соль и перемешайте."],
                }
            ]
        }
    )


class Generator:
    """Record non-personal stock input and return a bounded known proposal."""

    source = "AI · fake provider"

    def __init__(self):
        """Initialize synthetic call history."""
        self.calls = []

    async def suggest(self, stock, *, excluded_titles=()):
        """Return proposals without reading accounts or changing inventory."""
        self.calls.append(stock)
        return suggestions()


def make_service(sessions, generator, today=date.today):
    """Disable elapsed cooldown in deterministic tests while keeping duplicate protection."""
    return RecipeService(sessions, generator, TrialAdmission(None, 0, lambda: 0), today)


@pytest.mark.parametrize("postgres", [False, True])
def test_recipe_favorite_snapshot_persistence_and_foreign_access(postgres):
    """Saved snapshots survive service recreation; repeats and foreign actions cannot alter stock."""
    if postgres and not os.getenv("TEST_DATABASE_URL"):
        pytest.skip("PostgreSQL not configured")
    url = os.environ["TEST_DATABASE_URL"] if postgres else "sqlite+aiosqlite:///:memory:"

    async def run():
        async with database(url) as (accounts, sessions):
            await accounts.register(1, "Owner")
            await accounts.register(2, "Other")
            await accounts.add(1, "milk", BatchInput(name="Молоко", quantity=1, unit="l"))
            generator = Generator()
            recipes = make_service(sessions, generator)
            before = await accounts.inventory(1)
            views = await recipes.generate(1, 10)
            view = views[0]
            assert view.ingredients[0].status == Availability.AVAILABLE
            assert view.ingredients[1].status == Availability.MISSING
            assert "срок по оценке" in view.ingredients[0].note
            await recipes.favorite(1, view.id, True)
            await recipes.favorite(1, view.id, True)
            restarted = make_service(sessions, generator)
            assert await restarted.favorites(1) == [(view.id, view.snapshot.proposal.title)]
            assert (await restarted.get(1, view.id)).favorite
            assert len(generator.calls) == 1
            for action in [restarted.get(2, view.id), restarted.favorite(2, view.id, False)]:
                with pytest.raises(AccessDenied):
                    await action
            assert await restarted.favorites(2) == []
            await restarted.generate(1, 11)
            assert (await restarted.get(1, view.id)).favorite
            await restarted.favorite(1, view.id, False)
            assert await restarted.favorites(1) == []
            assert await accounts.inventory(1) == before

    asyncio.run(run())


def test_expired_estimates_excluded_and_full_inventory_read():
    """The generator sees beyond the first fridge page and never receives expired batches."""

    async def run():
        async with database() as (accounts, sessions):
            await accounts.register(1, "Owner")
            for index in range(9):
                await accounts.add(1, str(index), BatchInput(name=f"Продукт {index}"))
            await accounts.add(
                1,
                "old",
                BatchInput(
                    name="Старое молоко",
                    expiry=date.today() - timedelta(days=1),
                ),
            )
            generator = Generator()
            recipes = make_service(sessions, generator)
            await recipes.generate(1, 100)
            assert len(generator.calls[0]) == 9
            assert all(row.name != "Старое молоко" for row in generator.calls[0])
            with pytest.raises(RecognitionFailure) as duplicate:
                await recipes.generate(1, 100)
            assert duplicate.value.code == FailureCode.DUPLICATE
            assert len(generator.calls) == 1

    asyncio.run(run())


def test_generator_failure_preserves_saved_cards_and_inventory():
    """A provider failure cannot clear favorites or partially persist a generation."""

    class Failing(Generator):
        """Simulate a safe free-tier provider rejection."""

        async def suggest(self, stock, *, excluded_titles=()):
            """Reject without a fallback or side effect."""
            raise RecognitionFailure(FailureCode.QUOTA)

    async def run():
        async with database() as (accounts, sessions):
            await accounts.register(1, "Owner")
            await accounts.add(1, "milk", BatchInput(name="Молоко"))
            good = make_service(sessions, Generator())
            view = (await good.generate(1, 1))[0]
            await good.favorite(1, view.id, True)
            before = await accounts.inventory(1)
            bad = make_service(sessions, Failing())
            with pytest.raises(RecognitionFailure):
                await bad.generate(1, 2)
            assert (await good.get(1, view.id)).favorite
            assert await accounts.inventory(1) == before

    asyncio.run(run())


def test_account_blocked_during_generation_cannot_publish_snapshots():
    """Rechecking authority after an external await rejects a newly blocked account."""

    async def run():
        async with database() as (accounts, sessions):
            await accounts.register(99, "Admin")
            owner = await accounts.register(1, "Owner")
            await accounts.add(1, "milk", BatchInput(name="Молоко"))

            class Blocking(Generator):
                """Change account status while the synthetic AI request is in flight."""

                async def suggest(self, stock, *, excluded_titles=()):
                    """Model the administrative race before returning valid proposals."""
                    await accounts.change_status(99, owner.id, owner.version, True, "Synthetic")
                    return suggestions()

            with pytest.raises(AccessDenied):
                await make_service(sessions, Blocking()).generate(1, 1)

    asyncio.run(run())


@pytest.mark.parametrize("expiry_source", ["user", "estimated"])
def test_expired_dates_are_unavailable_for_any_source(expiry_source):
    """An estimated past date cannot be promoted to usable stock."""
    row = BatchView(
        id="synthetic",
        name="Молоко",
        quantity=2,
        unit="l",
        expiry=date(2026, 10, 29),
        expiry_source=expiry_source,
    )
    result = check_ingredient(
        Ingredient(name="Молоко", quantity=100, unit="ml"),
        [row],
        date(2026, 10, 30),
    )
    assert result.status == Availability.MISSING
    assert "истёк" in result.note


def test_unknown_quantity_units_and_estimates_are_explicit():
    """Unknown quantities cannot be asserted sufficient and estimated dates stay labeled."""
    item = Ingredient(name="Молоко", quantity=200, unit="ml")
    row = BatchView(
        id="synthetic",
        name="Молоко",
        quantity=None,
        unit=None,
        expiry=date(2026, 11, 5),
        expiry_source="estimated",
    )
    result = check_ingredient(item, [row], date(2026, 10, 30))
    assert result.status == Availability.CHECK
    assert result.confirmed_expiry is None and "срок по оценке" in result.note


@pytest.mark.parametrize("provider", ["groq", "openrouter", "polza"])
def test_recipe_adapter_contract_and_validation(provider):
    """Проверить выбор модели и отсутствие идентификаторов владельца в запросе рецептов.

    Args:
        provider: Провайдер, настроенный для генерации рецептов.
    """

    async def run():
        calls = []

        def handle(request):
            payload = json.loads(request.content)
            calls.append(payload)
            context = payload["messages"][1]["content"]
            assert "secret-owner" not in context and "telegram" not in context
            assert "Молоко" in context
            assert json.loads(context)["excluded_titles"] == ["Прежнее блюдо"]
            if provider == "groq":
                assert payload["response_format"]["json_schema"]["name"] == "recipe_suggestions"
            elif provider == "polza":
                assert request.url.host == "polza.ai"
                assert payload["model"] == "openai/gpt-5.4-mini"
                assert payload["reasoning"] == {"effort": "none"}
                assert payload["response_format"] == {"type": "json_object"}
            else:
                assert payload["model"] == "openai/gpt-4.1-mini"
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "finish_reason": "stop",
                            "message": {"content": suggestions().model_dump_json()},
                        }
                    ]
                },
            )

        key = provider
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            ports = create_ai_adapters(
                settings(provider, **{key: SecretStr("fake-key")}).ai, client
            )
            stock = [
                BatchView(
                    id="secret-owner",
                    name="Молоко",
                    quantity=1,
                    unit="l",
                    expiry=None,
                    expiry_source="unknown",
                )
            ]
            assert (
                await ports.recipes.suggest(stock, excluded_titles=("Прежнее блюдо",))
                == suggestions()
            )
        assert len(calls) == 1

    asyncio.run(run())


def test_recipe_menu_favorite_buttons_and_reopen_without_generation(recognition):
    """Menu routes produce readable cards, persist favorites and edit repeated actions."""

    async def run():
        async with database() as (accounts, sessions):
            await accounts.register(1, "Owner")
            await accounts.add(1, "milk", BatchInput(name="Молоко", quantity=1, unit="l"))
            generator = Generator()
            recipes = make_service(sessions, generator)
            session = Session(b"")
            bot = Bot("123456:TEST", session=session)
            dispatcher = create_dispatcher(
                PhotoTrial(FakeRecognizer(recognition), None), accounts, recipes
            )
            await dispatcher.feed_update(bot, update(1, "Что приготовить", 10))
            assert (
                session.methods[-1].reply_markup.inline_keyboard[0][0].text == "🔄 Другие рецепты"
            )
            assert (
                session.methods[-1].reply_markup.inline_keyboard[-1][0].callback_data == "menu:home"
            )
            card = session.methods[-2]
            assert isinstance(card, SendMessage)
            assert "Как приготовить" in card.text and "Нужно дополнить" in card.text
            assert card.reply_markup.inline_keyboard[-1][0].callback_data == "menu:home"
            assert all(
                button.style == "primary"
                for row in card.reply_markup.inline_keyboard
                for button in row
            )
            assert "AI" in card.text and "Соль" in card.text
            save = card.reply_markup.inline_keyboard[0][0].callback_data
            await dispatcher.feed_update(bot, callback(1, save))
            assert isinstance(session.methods[-1], EditMessageText)
            assert "В избранном" in session.methods[-1].reply_markup.inline_keyboard[0][0].text
            await dispatcher.feed_update(bot, callback(1, save, 101))
            await dispatcher.feed_update(bot, update(1, "Избранное", 11))
            open_card = session.methods[-1].reply_markup.inline_keyboard[0][0].callback_data
            await dispatcher.feed_update(bot, callback(1, open_card, 102))
            assert "Молоко с солью" in session.methods[-1].text
            assert len(generator.calls) == 1

    asyncio.run(run())


def test_duplicate_ingredients_rejected():
    """A recipe cannot count the same stock twice by repeating the ingredient."""
    data = suggestions().model_dump()
    data["recipes"][0]["ingredients"].append(data["recipes"][0]["ingredients"][0])
    with pytest.raises(ValidationError):
        RecipeSuggestions.model_validate(data)


def test_blocked_user_old_recipe_buttons_are_denied_without_ai(recognition):
    """Old recipe and favorite callbacks receive a denial without loading private cards."""

    async def run():
        async with database() as (accounts, sessions):
            await accounts.register(99, "Admin")
            owner = await accounts.register(1, "Owner")
            await accounts.add(1, "milk", BatchInput(name="Молоко"))
            generator = Generator()
            recipes = make_service(sessions, generator)
            session = Session(b"")
            bot = Bot("123456:TEST", session=session)
            dispatcher = create_dispatcher(
                PhotoTrial(FakeRecognizer(recognition), None), accounts, recipes
            )
            await accounts.change_status(99, owner.id, owner.version, True, "Synthetic")
            await dispatcher.feed_update(bot, callback(1, "recipes:new"))
            assert "заблокирован" in session.methods[-1].text
            await dispatcher.feed_update(bot, callback(1, "favorites:0", 101))
            assert "недоступно" in session.methods[-1].text
            assert not generator.calls
            assert not any(isinstance(method, EditMessageText) for method in session.methods)

    asyncio.run(run())


@pytest.mark.parametrize(
    ("source", "label"),
    [
        ("AI · OpenRouter / openai/gpt-4.1-mini", "GPT-4.1 mini"),
        ("AI · Groq / qwen/qwen3.8-27b", "Qwen3.8 27B"),
        ("AI · LegacyCloud / glm-4.7-flash", "glm-4.7-flash"),
        ("openai/gpt-4.1-mini", "GPT-4.1 mini"),
        ("AI · provider without model", "Модель не указана"),
        ("AI · OpenRouter / vendor/model<unsafe>", "model&lt;unsafe&gt;"),
    ],
)
def test_recipe_card_shows_only_model_without_changing_provenance(source, label):
    """Скрыть провайдера в карточке, сохранив атрибуцию исходного рецепта.

    Args:
        source: Источник текущего или ранее сохранённого рецепта.
        label: Ожидаемая безопасная подпись модели.
    """
    from ingredia.adapters.telegram.recipe_views import recipe_card
    from ingredia.recipes.models import RecipeSnapshot, RecipeView

    view = RecipeView(
        id="recipe",
        snapshot=RecipeSnapshot(proposal=suggestions().recipes[0], source=source),
        favorite=False,
        ingredients=[],
    )
    rendered = recipe_card(view)
    assert f"<i>{label}</i>" in rendered
    assert "OpenRouter" not in rendered and "Groq" not in rendered and "LegacyCloud" not in rendered
    assert "openai/" not in rendered and "AI ·" not in rendered and "<unsafe>" not in rendered
    assert view.snapshot.source == source


@pytest.mark.parametrize("postgres", [False, True])
def test_more_recipes_history_favorites_replay_and_foreign_owner(postgres):
    """Продолжить подборку без повторов и потери прежних карточек.

    Args:
        postgres: Проверять в изолированной схеме PostgreSQL вместо SQLite.
    """
    if postgres and not os.getenv("TEST_DATABASE_URL"):
        pytest.skip("PostgreSQL not configured")
    url = os.environ["TEST_DATABASE_URL"] if postgres else "sqlite+aiosqlite:///:memory:"

    class Alternatives(Generator):
        """Вернуть разные варианты и записать переданные исключения."""

        async def suggest(self, stock, *, excluded_titles=()):
            self.calls.append(excluded_titles)
            result = suggestions()
            result.recipes[0].title = "Первое блюдо" if not excluded_titles else "Второе блюдо"
            return result

    async def run():
        async with database(url) as (accounts, sessions):
            await accounts.register(1, "Owner")
            await accounts.register(2, "Other")
            await accounts.add(1, "milk", BatchInput(name="Молоко"))
            generator = Alternatives()
            service = make_service(sessions, generator)
            first = (await service.generate(1, 1))[0]
            await service.favorite(1, first.id, True)
            with pytest.raises(AccessDenied):
                await service.generate(2, 2, previous_id=first.id)
            assert len(generator.calls) == 1
            second = (await service.generate(1, 3, previous_id=first.id))[0]
            assert generator.calls[-1] == ("Первое блюдо",)
            assert second.snapshot.seen_titles == ["Первое блюдо", "Второе блюдо"]
            assert (await service.get(1, first.id)).favorite
            with pytest.raises(AccessDenied):
                await service.generate(1, 4, previous_id=first.id)
            assert len(generator.calls) == 2
            with pytest.raises(RecognitionFailure) as repeated:
                await service.generate(1, 5, previous_id=second.id)
            assert repeated.value.code == FailureCode.NO_NEW_RECIPES
            assert len(generator.calls) == 3
            assert (await service.get(1, second.id)).snapshot.proposal.title == "Второе блюдо"
            assert len(await accounts.inventory(1)) == 1

    asyncio.run(run())


def test_more_recipes_button_round_trip(recognition):
    """Запросить новую подборку кнопкой и сохранить доступ к прежней карточке.

    Args:
        recognition: Подготовленное наблюдение для fake Telegram.
    """

    class Alternatives(Generator):
        """Вернуть новый заголовок при явном продолжении."""

        async def suggest(self, stock, *, excluded_titles=()):
            self.calls.append(excluded_titles)
            result = suggestions()
            result.recipes[0].title = "Другая идея" if excluded_titles else "Первая идея"
            return result

    async def run():
        async with database() as (accounts, sessions):
            await accounts.register(1, "Owner")
            await accounts.add(1, "milk", BatchInput(name="Молоко"))
            generator = Alternatives()
            service = make_service(sessions, generator)
            session = Session(b"")
            bot = Bot("123456:TEST", session=session)
            dispatcher = create_dispatcher(
                PhotoTrial(FakeRecognizer(recognition), None), accounts, service
            )
            await dispatcher.feed_update(bot, update(1, "Что приготовить", 1))
            first_card = session.methods[-2]
            first_id = first_card.reply_markup.inline_keyboard[0][0].callback_data.partition(":")[2]
            more = session.methods[-1].reply_markup.inline_keyboard[0][0]
            assert more.text == "🔄 Другие рецепты" and more.callback_data.startswith(
                "recipes:more:"
            )
            await dispatcher.feed_update(bot, callback(1, more.callback_data))
            assert "Другая идея" in session.methods[-2].text
            assert generator.calls == [(), ("Первая идея",)]
            assert (await service.get(1, first_id)).snapshot.proposal.title == "Первая идея"
            await bot.session.close()

    asyncio.run(run())


def test_recipe_history_limit_stops_before_another_ai_call():
    """Остановить достигшую лимита цепочку до нового платного запроса."""
    from ingredia.recipes.models import MAX_RECIPE_HISTORY
    from ingredia.storage.models import Recipe

    async def run():
        async with database() as (accounts, sessions):
            await accounts.register(1, "Owner")
            await accounts.add(1, "milk", BatchInput(name="Молоко"))
            generator = Generator()
            service = make_service(sessions, generator)
            view = (await service.generate(1, 1))[0]
            async with sessions.begin() as session:
                row = await session.get(Recipe, view.id)
                row.payload = {
                    **row.payload,
                    "seen_titles": [f"Блюдо {i}" for i in range(MAX_RECIPE_HISTORY)],
                }
            with pytest.raises(RecognitionFailure) as failure:
                await service.generate(1, 2, previous_id=view.id)
            assert failure.value.code == FailureCode.NO_NEW_RECIPES
            assert len(generator.calls) == 1

    asyncio.run(run())
