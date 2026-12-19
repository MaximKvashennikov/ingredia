"""Точка запуска ботов Telegram с общей конфигурацией журналирования."""

import uvicorn

from ingredia.logging_config import configure_logging
from ingredia.settings import get_settings


def main() -> None:
    """Настроить журналирование и запустить один процесс приложения."""
    config = get_settings()
    secrets = tuple(
        secret
        for secret in (
            config.telegram.user.token,
            config.telegram.admin.token,
            config.ai.groq.api_key,
            config.ai.openrouter.api_key,
            config.ai.polza.api_key,
            config.database.url,
        )
        if secret is not None
    )
    configure_logging(config.logging.level, secrets)
    uvicorn.run(
        "ingredia.app:create_app",
        factory=True,
        host="0.0.0.0",
        port=8000,
        log_config=None,
    )


if __name__ == "__main__":
    main()
