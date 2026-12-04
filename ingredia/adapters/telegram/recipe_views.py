"""Компактные карточки рецептов с названием модели и доступностью ингредиентов."""

from html import escape

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from ingredia.adapters.telegram.menu import with_menu
from ingredia.adapters.telegram.views import unit_label
from ingredia.recipes.models import Availability, RecipeView


def model_name(source: str) -> str:
    """Извлечь название модели из текущего или сохранённого источника рецепта.

    Args:
        source: Сохранённая атрибуция с провайдером и ID модели либо сам ID модели.

    Returns:
        Название модели без провайдера; при отсутствии модели — нейтральная подпись.
    """
    model = source.rsplit("/", 1)[-1].strip()
    if not model or model.startswith("AI · "):
        return "Модель не указана"
    names = {"gpt-4.1-mini": "GPT-4.1 mini", "qwen3.8-27b": "Qwen3.8 27B"}
    return names.get(model, model)


def recipe_card(view: RecipeView) -> str:
    """Сформировать рецепт с названием модели и проверенной доступностью продуктов.

    Args:
        view: Собственный сохранённый рецепт с рассчитанными статусами ингредиентов.

    Returns:
        HTML-карточка с моделью, ингредиентами и шагами приготовления.
    """
    recipe = view.snapshot.proposal
    lines = [
        f"🍳 <b>{escape(recipe.title)}</b>",
        f"👥 Порций: {recipe.servings} · ⏱ {recipe.minutes} мин.",
        f"<i>{escape(model_name(view.snapshot.source))}</i>",
    ]
    headings = {
        Availability.AVAILABLE: "✅ Есть по учёту",
        Availability.CHECK: "❓ Проверьте количество",
        Availability.MISSING: "🛒 Нужно дополнить",
    }
    for status, heading in headings.items():
        items = [item for item in view.ingredients if item.status == status]
        if not items:
            continue
        lines.extend(["", f"<b>{heading}</b>"])
        for item in items:
            ingredient = item.ingredient
            lines.append(
                f"• {escape(ingredient.name)} — {ingredient.quantity:g} "
                f"{unit_label(ingredient.unit)}"
            )
            if item.note != "Количество есть":
                lines.append(f"  <i>{escape(item.note)}</i>")
    lines.extend(["", "<b>Как приготовить</b>"])
    lines.extend(f"{i}. {escape(step)}" for i, step in enumerate(recipe.steps, 1))
    dates = [item.confirmed_expiry for item in view.ingredients if item.confirmed_expiry]
    if dates:
        lines.extend(["", f"📅 Ближайший подтверждённый срок: {min(dates):%d.%m.%Y}."])
    lines.extend(["", "Рецепт предложен AI. Проверьте продукты; запасы не списываются."])
    return "\n".join(lines)


def recipe_buttons(view: RecipeView) -> InlineKeyboardMarkup:
    """Сформировать кнопки избранного и возврата в холодильник.

    Args:
        view: Рецепт с идентификатором и текущим состоянием избранного.

    Returns:
        Клавиатура избранного, холодильника и главного меню с контрастными действиями.
    """
    action = "unsave" if view.favorite else "save"
    label = "⭐ В избранном · убрать" if view.favorite else "🤍 Сохранить рецепт"
    return with_menu(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=label, callback_data=f"{action}:{view.id}", style="primary"
                )
            ],
            [
                InlineKeyboardButton(
                    text="⭐ Моё избранное", callback_data="favorites:0", style="primary"
                )
            ],
            [
                InlineKeyboardButton(
                    text="🧊 К холодильнику", callback_data="fridge:0", style="primary"
                )
            ],
        ]
    )
