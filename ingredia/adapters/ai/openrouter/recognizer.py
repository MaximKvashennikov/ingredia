"""Распознавание покупок через OpenRouter."""

import httpx
from pydantic import SecretStr

from ingredia.adapters.ai.chat_completions.recognizer import JsonChatRecognizer
from ingredia.adapters.ai.openrouter.client import OpenRouterClient
from ingredia.adapters.ai.openrouter.models import OpenRouterRequest


class OpenRouterRecognizer(JsonChatRecognizer):
    """Подключить распознавание фото и текста к OpenRouter."""

    def __init__(
        self, client: httpx.AsyncClient, api_key: SecretStr, vision_model: str, text_model: str
    ) -> None:
        """Выбрать транспорт OpenRouter и модели распознавания.

        Args:
            client: Общий HTTP-клиент приложения.
            api_key: Секретный ключ OpenRouter.
            vision_model: Модель для фото продуктов и чеков.
            text_model: Модель для свободного списка покупок.
        """
        super().__init__(
            OpenRouterClient(client, api_key), OpenRouterRequest, vision_model, text_model
        )
