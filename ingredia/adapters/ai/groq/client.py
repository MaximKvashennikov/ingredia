"""Подключение Groq через общий транспорт Chat Completions."""

import httpx
from pydantic import SecretStr

from ingredia.adapters.ai.chat_completions.client import ChatCompletionClient
from ingredia.adapters.ai.groq.constants import ENDPOINT
from ingredia.adapters.ai.groq.errors import provider_failure


class GroqClient(ChatCompletionClient):
    """Зафиксировать endpoint и политику ошибок Groq без зависимости от других провайдеров."""

    def __init__(self, client: httpx.AsyncClient, api_key: SecretStr) -> None:
        """Настроить HTTP-транспорт Groq.

        Args:
            client: Общий HTTP-клиент приложения.
            api_key: Секретный ключ Groq.
        """
        super().__init__(client, api_key, ENDPOINT, provider_failure)
