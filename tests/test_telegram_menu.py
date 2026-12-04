"""Проверки восстановления меню без Telegram API и без управления клиентом."""

import asyncio

import pytest
from aiogram import Bot
from aiogram.methods import SendMessage, SetChatMenuButton, SetMyCommands
from sqlalchemy import update as sql_update
from test_accounts import database
from test_navigation import Session, callback, update
from test_telegram import FakeRecognizer

from ingredia.adapters.telegram import create_dispatcher
from ingredia.adapters.telegram.commands import configure_menu
from ingredia.adapters.telegram.menu import Menu
from ingredia.recognition.service import PhotoTrial
from ingredia.storage.models import Account


class CommandSession(Session):
    """Имитировать настройку системного меню с записью запросов."""

    async def make_request(self, bot, method, timeout=None):
        """Принять настройки команд либо передать запрос обычному fake-транспорту.

        Args:
            bot: Синтетический клиент Telegram.
            method: Перехваченный запрос Bot API.
            timeout: Необязательный таймаут совместимого интерфейса.

        Returns:
            True для настроек либо синтетический ответ родительского транспорта.
        """
        if isinstance(method, SetMyCommands | SetChatMenuButton):
            self.methods.append(method)
            return True
        return await super().make_request(bot, method, timeout)


def test_startup_configures_system_menu_for_private_chats(recognition):
    """Зарегистрировать доступные команды при запуске рабочего диспетчера.

    Args:
        recognition: Синтетический результат для fake AI.
    """

    async def run():
        async with database() as (service, _):
            transport = CommandSession(b"")
            bot = Bot("123456:TEST", session=transport)
            dispatcher = create_dispatcher(PhotoTrial(FakeRecognizer(recognition), None), service)
            await dispatcher.emit_startup(bot=bot)
            commands, button = transport.methods
            assert isinstance(commands, SetMyCommands)
            assert commands.scope.type == "all_private_chats"
            assert [item.command for item in commands.commands] == ["menu", "fridge", "help"]
            assert isinstance(button, SetChatMenuButton) and button.menu_button.type == "commands"
            await dispatcher.feed_update(bot, update(1, "/help"))
            assert "Как пользоваться" in transport.methods[-1].text
            await bot.session.close()

    asyncio.run(run())


def test_menu_configuration_failure_preserves_working_dispatcher(caplog):
    """Не прерывать работу бота из-за недоступности необязательной настройки меню.

    Args:
        caplog: Перехват безопасных диагностических сообщений.
    """

    class UnavailableSession(CommandSession):
        """Имитировать сетевой сбой без внешних запросов."""

        async def make_request(self, bot, method, timeout=None):
            """Поднять сетевой сбой вместо настройки команд.

            Args:
                bot: Синтетический клиент Telegram.
                method: Неотправленный запрос Bot API.
                timeout: Неиспользуемый таймаут fake-транспорта.

            Raises:
                OSError: Синтетический отказ соединения.
            """
            raise OSError("synthetic")

    async def run():
        bot = Bot("123456:TEST", session=UnavailableSession(b""))
        await configure_menu(bot)
        await bot.session.close()

    asyncio.run(run())
    assert "category=OSError" in caplog.text


@pytest.mark.parametrize("label", ["/menu", Menu.HOME, "🏠 В меню", "Меню"])
def test_menu_commands_restore_persistent_keyboard_and_leave_feedback(recognition, label):
    """Восстановить меню через новые и старые подписи без передачи текста в AI.

    Args:
        recognition: Синтетический результат fake AI.
        label: Команда или подпись текущей либо старой клавиатуры.
    """

    async def run():
        async with database() as (service, _):
            await service.register(99, "Synthetic admin")
            await service.register(1, "Synthetic")
            await service.feedback.begin(1)
            recognizer = FakeRecognizer(recognition)
            transport = Session(b"")
            bot = Bot("123456:TEST", session=transport)
            dispatcher = create_dispatcher(PhotoTrial(recognizer, None), service)
            await dispatcher.feed_update(bot, update(1, label))
            message = transport.methods[-1]
            assert isinstance(message, SendMessage)
            assert message.reply_markup.is_persistent is True
            assert message.reply_markup.one_time_keyboard is False
            assert Menu.HOME in [item.text for row in message.reply_markup.keyboard for item in row]
            assert not await service.feedback.accepts(1, "unrelated")
            assert recognizer.calls == 0
            assert (await service.feedback.inbox(99)).total == 0
            await bot.session.close()

    asyncio.run(run())


def test_inline_menu_uses_clicking_user_and_cancels_only_own_feedback(recognition):
    """Кнопка восстанавливает меню отправителя и сохраняет чужой режим обращения.

    Args:
        recognition: Синтетический результат fake AI.
    """

    async def run():
        async with database() as (service, sessions):
            await service.register(99, "Synthetic admin")
            for actor in (1, 2):
                await service.register(actor, "Synthetic")
                await service.feedback.begin(actor)
            transport = Session(b"")
            bot = Bot("123456:TEST", session=transport)
            dispatcher = create_dispatcher(PhotoTrial(FakeRecognizer(recognition), None), service)
            await dispatcher.feed_update(bot, callback(1, "menu:home"))
            message = transport.methods[-1]
            assert isinstance(message, SendMessage) and message.chat_id == 1
            assert message.reply_markup.is_persistent is True
            assert not await service.feedback.accepts(1, "unrelated")
            assert await service.feedback.accepts(2, "unrelated")
            assert (await service.feedback.inbox(99)).total == 0
            assert await service.inventory(1) == []
            async with sessions.begin() as session:
                await session.execute(
                    sql_update(Account).where(Account.telegram_id == 2).values(blocked=True)
                )
            sent = sum(isinstance(item, SendMessage) for item in transport.methods)
            await dispatcher.feed_update(bot, callback(2, "menu:home", 101))
            assert transport.methods[-1].show_alert is True
            assert sum(isinstance(item, SendMessage) for item in transport.methods) == sent
            await bot.session.close()

    asyncio.run(run())
