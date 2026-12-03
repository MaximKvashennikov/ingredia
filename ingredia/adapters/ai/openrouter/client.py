"""Подключение OpenRouter через общий транспорт с ограничением размера ответа."""

import httpx
from pydantic import SecretStr

from ingredia.adapters.ai.chat_completions.client import ChatCompletionClient
from ingredia.adapters.ai.openrouter.constants import ENDPOINT
from ingredia.adapters.ai.openrouter.errors import provider_failure


class OpenRouterClient(ChatCompletionClient):
    """Использовать фиксированный endpoint и отдельную политику ошибок OpenRouter."""

    def __init__(self, client: httpx.AsyncClient, api_key: SecretStr) -> None:
        """Передать общий жизненный цикл HTTP-клиента без повторов и перенаправлений.

        Args:
            client: HTTP-клиент, жизненным циклом которого управляет приложение.
            api_key: Отдельный секретный ключ OpenRouter.
        """
        super().__init__(client, api_key, ENDPOINT, provider_failure)
