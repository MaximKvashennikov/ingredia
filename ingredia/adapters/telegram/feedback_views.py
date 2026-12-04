"""Подписи и кнопки пользовательского диалога обратной связи."""

from enum import StrEnum

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup


class FeedbackReply(StrEnum):
    """Явные состояния отправки обращения без технических подробностей."""

    REQUEST = (
        "✉️ Обратная связь\n\n"
        "Опишите проблему или предложите улучшение одним текстовым сообщением до 3000 символов.\n"
        "Администратор увидит сообщение и ваше имя в Telegram.\n\n"
        "Чтобы выйти без отправки, нажмите «Отмена» или выберите раздел меню."
    )
    UNAVAILABLE = "Не удалось сохранить или загрузить обращение. Попробуйте ещё раз немного позже."
    SENT = "✅ Сообщение передано администратору. Спасибо за обратную связь!"
    CANCELLED = "Отправка отменена. Сообщение не сохранено."
    TEXT_ONLY = "Опишите обращение текстом. Фото и другие вложения здесь пока не принимаются."
    TOO_LONG = "Нужен непустой текст до 3000 символов. Эмодзи могут занимать больше одного символа."
    EXPIRED = "Время отправки истекло. Откройте «Помощь → Обратная связь» ещё раз."
    RATE_LIMITED = "Предыдущее обращение уже принято. Новое можно отправить через минуту."


def feedback_keyboard(cancel: bool = False) -> InlineKeyboardMarkup:
    """Сформировать вход в диалог либо его безопасную отмену.

    Args:
        cancel: True для кнопки отмены; False для начала нового обращения.

    Returns:
        Одна явная inline-кнопка соответствующего действия.
    """
    button = InlineKeyboardButton(
        text="✉️ Обратная связь", callback_data="feedback:start", style="primary"
    )
    if cancel:
        button = InlineKeyboardButton(text="Отмена", callback_data="feedback:cancel")
    return InlineKeyboardMarkup(inline_keyboard=[[button]])
