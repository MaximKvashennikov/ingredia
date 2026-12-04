"""Читаемые карточки обращений и ограниченная навигация inbox."""

from datetime import UTC, datetime
from html import escape
from zoneinfo import ZoneInfo

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from ingredia.feedback.models import FeedbackPage, FeedbackView


def _date(value: datetime) -> str:
    """Показать время в календаре продукта.

    Args:
        value: Дата из хранилища; наивное значение трактуется как UTC.

    Returns:
        День, месяц и время в часовом поясе Москвы.
    """
    aware = value if value.tzinfo else value.replace(tzinfo=UTC)
    return aware.astimezone(ZoneInfo("Europe/Moscow")).strftime("%d.%m.%Y %H:%M")


def inbox_text(page: FeedbackPage) -> str:
    """Сформировать компактный список без пользовательской HTML-разметки.

    Args:
        page: Проверенная страница обращений.

    Returns:
        Экранированный HTML списка либо пустое состояние.
    """
    if not page.items:
        return "✉️ <b>Обратная связь</b>\n\nПока нет обращений."
    lines = [
        "✉️ <b>Обратная связь</b>",
        f"Всего: {page.total} · Страница {page.page + 1} из {(page.total + 5) // 6}",
    ]
    for number, item in enumerate(page.items, page.page * 6 + 1):
        preview = " ".join(item.text.split())
        preview = preview[:79] + "…" if len(preview) > 80 else preview
        lines.append(
            f"\n<b>{number}. {escape(item.author_name)}</b> · {_date(item.created_at)}\n{escape(preview)}"
        )
    lines.append("\nВыберите обращение, чтобы прочитать целиком.")
    return "\n".join(lines)


def inbox_keyboard(page: FeedbackPage) -> InlineKeyboardMarkup:
    """Сформировать короткие кнопки чтения и перелистывания.

    Args:
        page: Проверенная страница из не более шести обращений.

    Returns:
        Кнопки с ID обращений без их текста и персональных данных в callback.
    """
    rows = [
        [
            InlineKeyboardButton(
                text=f"{number}. Читать", callback_data=f"fbadmin:open:{item.id}:{page.page}"
            )
        ]
        for number, item in enumerate(page.items, page.page * 6 + 1)
    ]
    navigation = []
    if page.page:
        navigation.append(
            InlineKeyboardButton(text="← Назад", callback_data=f"fbadmin:page:{page.page - 1}")
        )
    if (page.page + 1) * 6 < page.total:
        navigation.append(
            InlineKeyboardButton(text="Далее →", callback_data=f"fbadmin:page:{page.page + 1}")
        )
    if navigation:
        rows.append(navigation)
    rows.append(
        [InlineKeyboardButton(text="🔄 Обновить", callback_data=f"fbadmin:page:{page.page}")]
    )
    rows.append([InlineKeyboardButton(text="🏠 Главное меню", callback_data="ahome")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def feedback_card(item: FeedbackView) -> str:
    """Показать полный текст отдельно от метаданных автора.

    Args:
        item: Обращение, разрешённое сервисом для текущего администратора.

    Returns:
        HTML-карточка с экранированными именем и текстом, без активного пользовательского HTML.
    """
    return (
        f"✉️ <b>Обращение</b>\n\n<b>От:</b> {escape(item.author_name)}\n"
        f"Telegram ID: {item.author_telegram_id}\n{_date(item.created_at)}\n\n{escape(item.text)}"
    )
