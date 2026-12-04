"""Разделы пользовательского меню и кнопки быстрого возврата."""

from enum import StrEnum

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)


class Menu(StrEnum):
    """Понятные пользователю разделы с иконками."""

    FRIDGE = "🧊 Мой холодильник"
    PURCHASES = "🛒 Добавить покупки"
    RECIPES = "🍳 Что приготовить"
    FAVORITES = "⭐ Избранное"
    PROFILE = "👤 Личный кабинет"
    HELP = "❓ Помощь"
    HOME = "🏠 Меню"


def keyboard() -> ReplyKeyboardMarkup:
    """Сформировать постоянную клавиатуру основных разделов.

    Returns:
        Клавиатура с запросом постоянного отображения без автоматического скрытия.
    """
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=item.value) for item in row]
            for row in (
                (Menu.PURCHASES, Menu.FRIDGE),
                (Menu.RECIPES, Menu.FAVORITES),
                (Menu.PROFILE, Menu.HELP),
                (Menu.HOME,),
            )
        ],
        resize_keyboard=True,
        is_persistent=True,
        one_time_keyboard=False,
    )


def with_menu(inline_keyboard: list[list[InlineKeyboardButton]]) -> InlineKeyboardMarkup:
    """Добавить явный возврат в главное меню под действиями экрана.

    Args:
        inline_keyboard: Строки действий текущего экрана без кнопки главного меню.

    Returns:
        Новая клавиатура с отдельной последней строкой «Меню»; исходные строки не меняются.
    """
    return InlineKeyboardMarkup(
        inline_keyboard=[
            *inline_keyboard,
            [InlineKeyboardButton(text=Menu.HOME, callback_data="menu:home", style="primary")],
        ]
    )
