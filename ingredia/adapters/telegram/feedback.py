"""Устойчивый режим обратной связи перед обработкой покупок и медиа."""

from aiogram import F, Router
from aiogram.dispatcher.event.bases import SkipHandler
from aiogram.types import CallbackQuery, Message
from pydantic import ValidationError

from ingredia.accounts.models import AccessDenied
from ingredia.adapters.telegram.feedback_views import FeedbackReply, feedback_keyboard
from ingredia.adapters.telegram.menu import Menu, keyboard
from ingredia.feedback.models import (
    FeedbackExpired,
    FeedbackInput,
    FeedbackRateLimited,
    FeedbackUnavailable,
)
from ingredia.feedback.service import FeedbackService

NAVIGATION_TEXTS = frozenset(Menu) | {
    "В меню",
    "Меню",
    "🏠 В меню",
    "Мой холодильник",
    "Личный кабинет",
    "Добавить покупки",
    "Помощь",
    "Избранное",
    "Что приготовить",
}


class FeedbackHandlers:
    """Перехватывать только сообщения открытого режима либо их повторную доставку."""

    def __init__(self, service: FeedbackService) -> None:
        """Сохранить независимый от Telegram сервис.

        Args:
            service: Транзакционные обращения с проверкой текущего доступа.
        """
        self.service = service

    async def begin(self, callback: CallbackQuery) -> None:
        """Открыть режим и объяснить, кому будет доступен текст.

        Args:
            callback: Нажатие пользователем кнопки обратной связи в личном чате.
        """
        try:
            await self.service.begin(callback.from_user.id)
        except FeedbackUnavailable:
            await callback.answer(FeedbackReply.UNAVAILABLE, show_alert=True)
            return
        except AccessDenied:
            await callback.answer("Нет доступа. Откройте /start.", show_alert=True)
            return
        await callback.answer()
        if isinstance(callback.message, Message):
            await callback.message.answer(
                FeedbackReply.REQUEST, parse_mode=None, reply_markup=feedback_keyboard(True)
            )

    async def cancel(self, callback: CallbackQuery) -> None:
        """Отменить только режим отправителя, сохранив ранее отправленные обращения.

        Args:
            callback: Нажатие отмены в личном чате.
        """
        try:
            await self.service.cancel(callback.from_user.id)
        except FeedbackUnavailable:
            await callback.answer(FeedbackReply.UNAVAILABLE, show_alert=True)
            return
        except AccessDenied:
            await callback.answer("Доступ запрещён.", show_alert=True)
            return
        await callback.answer("Отменено")
        if isinstance(callback.message, Message):
            await callback.message.answer(FeedbackReply.CANCELLED, reply_markup=keyboard())

    async def consume(self, message: Message) -> None:
        """Обработать обращение, не допуская передачи его текста или вложений в AI.

        Args:
            message: Входное личное сообщение с доверенной идентичностью отправителя.

        Raises:
            SkipHandler: Сообщение относится к обычной навигации или режим обращения не открыт.
        """
        if message.from_user is None:
            raise SkipHandler
        actor = message.from_user.id
        event = f"telegram:{message.chat.id}:{message.message_id}"
        try:
            accepts = await self.service.accepts(actor, event)
        except FeedbackUnavailable:
            await message.answer(FeedbackReply.UNAVAILABLE)
            return
        if not accepts:
            raise SkipHandler
        text = message.text or ""
        if text in NAVIGATION_TEXTS or text.startswith("/"):
            await self.service.cancel(actor)
            raise SkipHandler
        if message.text is None:
            await message.answer(FeedbackReply.TEXT_ONLY, reply_markup=feedback_keyboard(True))
            return
        try:
            content = FeedbackInput(text=text)
        except ValidationError:
            await message.answer(FeedbackReply.TOO_LONG, reply_markup=feedback_keyboard(True))
            return
        try:
            await self.service.send(actor, event, content)
        except FeedbackExpired:
            await self.service.cancel(actor)
            await message.answer(FeedbackReply.EXPIRED, reply_markup=keyboard())
            return
        except FeedbackUnavailable:
            await message.answer(FeedbackReply.UNAVAILABLE, reply_markup=feedback_keyboard(True))
            return
        except FeedbackRateLimited:
            await message.answer(FeedbackReply.RATE_LIMITED, reply_markup=feedback_keyboard(True))
            return
        await message.answer(FeedbackReply.SENT, reply_markup=keyboard())


def feedback_router(service: FeedbackService) -> Router:
    """Подключить режим до навигации и любого распознавания.

    Args:
        service: Сервис обращений с устойчивым режимом ввода.

    Returns:
        Маршрутизатор личных сообщений и явных кнопок начала и отмены.
    """
    view = FeedbackHandlers(service)
    router = Router(name="feedback")
    router.message.filter(F.chat.type == "private", F.from_user)
    router.callback_query.filter(F.message.chat.type == "private")
    router.callback_query.register(view.begin, F.data == "feedback:start")
    router.callback_query.register(view.cancel, F.data == "feedback:cancel")
    router.message.register(view.consume)
    return router
