"""Системная кнопка Telegram для доступа к меню при скрытой клавиатуре."""

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.types import BotCommand, BotCommandScopeAllPrivateChats, MenuButtonCommands

from ingredia.logging_config import get_logger

logger = get_logger(__name__)


async def configure_menu(bot: Bot) -> None:
    """Настроить системное меню команд пользовательского бота перед polling.

    Args:
        bot: Клиент пользовательского бота, проверенный при запуске приложения.
    """
    try:
        await bot.set_my_commands(
            [
                BotCommand(command="menu", description="🏠 Главное меню"),
                BotCommand(command="fridge", description="🧊 Мой холодильник"),
                BotCommand(command="help", description="❓ Помощь и обратная связь"),
            ],
            scope=BotCommandScopeAllPrivateChats(),
        )
        await bot.set_chat_menu_button(menu_button=MenuButtonCommands())
    except (TelegramAPIError, OSError) as error:
        logger.warning("Telegram menu setup failed: category=%s", type(error).__name__)
