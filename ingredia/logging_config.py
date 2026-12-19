"""Общая конфигурация журналирования и маскирования секретов."""

import logging
import time
from logging.config import dictConfig

from pydantic import SecretStr


class SecretRedactingFormatter(logging.Formatter):
    """Форматировать записи в UTC и скрывать настроенные секреты."""

    converter = staticmethod(time.gmtime)

    def __init__(self, secrets: tuple[str, ...] = ()) -> None:
        """Подготовить формат записей и значения для маскирования.

        Args:
            secrets: Секреты, которые следует скрывать во всех записях.
        """
        super().__init__(
            "%(asctime)s %(levelname)-8s %(name)s: %(message)s",
            datefmt="%Y-%m-%dT%H:%M:%SZ",
        )
        self._secrets = tuple(value for value in secrets if value)

    def format(self, record: logging.LogRecord) -> str:
        """Скрыть секреты в сформированной записи, включая стек ошибки.

        Args:
            record: Запись журнала приложения или библиотеки.

        Returns:
            Строка для вывода в журнал с замаскированными значениями.
        """
        text = super().format(record)
        for secret in self._secrets:
            text = text.replace(secret, "[REDACTED]")
        return text


def configure_logging(level: str, secrets: tuple[SecretStr, ...]) -> None:
    """Настроить журналирование приложения и библиотек перед запуском.

    Args:
        level: Минимальный уровень записей приложения.
        secrets: Секреты из конфигурации для маскирования в журнале.
    """
    dictConfig(
        {
            "version": 1,
            "disable_existing_loggers": False,
            "formatters": {
                "safe": {
                    "()": SecretRedactingFormatter,
                    "secrets": tuple(secret.get_secret_value() for secret in secrets),
                },
            },
            "handlers": {
                "console": {"class": "logging.StreamHandler", "formatter": "safe"},
            },
            "root": {"handlers": ["console"], "level": level},
            "loggers": {
                "uvicorn": {"handlers": [], "level": "INFO", "propagate": True},
                "uvicorn.error": {"handlers": [], "level": "INFO", "propagate": True},
                "uvicorn.access": {"handlers": [], "level": "WARNING", "propagate": True},
                "aiogram": {"handlers": [], "level": "INFO", "propagate": True},
                "httpx": {"handlers": [], "level": "WARNING", "propagate": True},
                "httpcore": {"handlers": [], "level": "WARNING", "propagate": True},
                "aiohttp": {"handlers": [], "level": "WARNING", "propagate": True},
            },
        }
    )


def get_logger(name: str) -> logging.Logger:
    """Получить именованный логгер с общей конфигурацией.

    Args:
        name: Имя модуля или подсистемы.

    Returns:
        Логгер для использования внутри модуля.
    """
    return logging.getLogger(name)
