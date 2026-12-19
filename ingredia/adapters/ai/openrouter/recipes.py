"""Подбор рецептов через OpenRouter."""

import httpx
from pydantic import SecretStr

from ingredia.adapters.ai.chat_completions.recipes import JsonChatRecipes
from ingredia.adapters.ai.openrouter.client import OpenRouterClient
from ingredia.adapters.ai.openrouter.models import OpenRouterRequest


class OpenRouterRecipeGenerator(JsonChatRecipes):
    """Подключить генерацию рецептов к OpenRouter."""

    def __init__(self, client: httpx.AsyncClient, api_key: SecretStr, model: str) -> None:
        """Выбрать транспорт OpenRouter и модель рецептов.

        Args:
            client: Общий HTTP-клиент приложения.
            api_key: Секретный ключ OpenRouter.
            model: Явный ID модели для рецептов.
        """
        super().__init__(OpenRouterClient(client, api_key), OpenRouterRequest, model, "OpenRouter")
