"""Чтение обращений только внутри авторизованного административного адаптера."""

from aiogram import Bot
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    LinkPreviewOptions,
    Message,
)

from ingredia.accounts.models import AccessDenied
from ingredia.adapters.telegram_admin.feedback_views import (
    feedback_card,
    inbox_keyboard,
    inbox_text,
)
from ingredia.adapters.telegram_admin.menu import admin_keyboard
from ingredia.adapters.telegram_admin.navigation import AdminNavigation
from ingredia.feedback.models import FeedbackUnavailable
from ingredia.feedback.service import FeedbackService


def _page(value: str) -> int:
    """Проверить недоверенный номер страницы до преобразования в число.

    Args:
        value: Строка из callback с номером от нуля до 100000.

    Returns:
        Номер страницы в допустимом диапазоне.

    Raises:
        ValueError: Строка содержит не ASCII-цифры или превышает диапазон.
    """
    if not value.isascii() or not value.isdigit() or len(value) > 6 or int(value) > 100000:
        raise ValueError("Некорректная страница")
    return int(value)


class AdminFeedback:
    """Отделить inbox от управления аккаунтами и отменять незавершённые админ-действия."""

    def __init__(self, service: FeedbackService, navigation: AdminNavigation) -> None:
        """Сохранить сервис и текущую административную навигацию.

        Args:
            service: Обращения с собственной серверной проверкой прав.
            navigation: Навигация для отмены незавершённых причин и подтверждений.
        """
        self.service = service
        self.navigation = navigation

    async def show(self, bot: Bot, actor: int, page: int) -> None:
        """Загрузить и показать страницу только после проверки сервисом.

        Args:
            bot: Клиент административного бота.
            actor: Проверенный идентификатор администратора и получателя.
            page: Номер страницы от нуля.
        """
        try:
            result = await self.service.inbox(actor, page)
        except FeedbackUnavailable:
            await bot.send_message(actor, "Не удалось открыть обращения. Попробуйте немного позже.")
            return
        await bot.send_message(
            actor,
            inbox_text(result),
            parse_mode="HTML",
            reply_markup=inbox_keyboard(result),
            link_preview_options=LinkPreviewOptions(is_disabled=True),
        )

    async def menu(self, message: Message, state: FSMContext, bot: Bot) -> None:
        """Открыть inbox из постоянного меню.

        Args:
            message: Личное сообщение администратора.
            state: Текущее административное состояние.
            bot: Клиент административного бота.
        """
        if message.from_user is None:
            return
        await self.navigation.reset_step(state, message.from_user.id)
        await message.answer("✉️ Открываю обратную связь…", reply_markup=admin_keyboard())
        await self.show(bot, message.from_user.id, 0)

    async def page(self, callback: CallbackQuery, state: FSMContext, bot: Bot) -> None:
        """Открыть страницу по недоверенной кнопке с повторной проверкой доступа.

        Args:
            callback: Кнопка пагинации личного inbox.
            state: Административное состояние отправителя.
            bot: Клиент административного бота.
        """
        try:
            page = _page((callback.data or "").removeprefix("fbadmin:page:"))
        except ValueError:
            await callback.answer("Недоступная страница.", show_alert=True)
            return
        await self.navigation.reset_step(state, callback.from_user.id)
        await self.show(bot, callback.from_user.id, page)
        await callback.answer()

    async def detail(self, callback: CallbackQuery, state: FSMContext, bot: Bot) -> None:
        """Открыть полное обращение без исполнения пользовательской разметки.

        Args:
            callback: Кнопка карточки с ID и номером страницы.
            state: Административное состояние отправителя.
            bot: Клиент административного бота.
        """
        try:
            prefix, action, identifier, raw_page = (callback.data or "").split(":")
            if prefix != "fbadmin" or action != "open":
                raise ValueError
            page = _page(raw_page)
            item = await self.service.detail(callback.from_user.id, identifier)
        except FeedbackUnavailable:
            await callback.answer(
                "Не удалось загрузить обращение. Попробуйте позже.", show_alert=True
            )
            return
        except (ValueError, AccessDenied):
            await callback.answer("Обращение недоступно.", show_alert=True)
            return
        await self.navigation.reset_step(state, callback.from_user.id)
        await bot.send_message(
            callback.from_user.id,
            feedback_card(item),
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [
                        InlineKeyboardButton(
                            text="← К обращениям", callback_data=f"fbadmin:page:{page}"
                        )
                    ],
                    [InlineKeyboardButton(text="🏠 Главное меню", callback_data="ahome")],
                ]
            ),
            link_preview_options=LinkPreviewOptions(is_disabled=True),
        )
        await callback.answer()
