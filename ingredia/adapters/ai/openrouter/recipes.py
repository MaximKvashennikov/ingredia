"""Подбор рецептов через явно выбранную модель OpenRouter."""

import httpx
from pydantic import SecretStr

from ingredia.accounts.models import BatchView
from ingredia.adapters.ai.chat_completions.models import RecipeInputMessage, SystemMessage
from ingredia.adapters.ai.chat_completions.output import parse_model
from ingredia.adapters.ai.openrouter.client import OpenRouterClient
from ingredia.adapters.ai.openrouter.models import OpenRouterRequest
from ingredia.recipes.models import RecipeSuggestions
from ingredia.recipes.prompting import recipe_prompt, stock_context


class OpenRouterRecipeGenerator:
    """Сформировать предложения без списания запасов и скрытого fallback.

    Attributes:
        source: Подпись провайдера и модели для сохранённого снимка рецепта.
    """

    def __init__(self, client: httpx.AsyncClient, api_key: SecretStr, model: str) -> None:
        """Сохранить транспорт и модель для генерации рецептов.

        Args:
            client: Общий HTTP-клиент приложения.
            api_key: Секретный ключ OpenRouter.
            model: Явный ID модели для рецептов.
        """
        self._api = OpenRouterClient(client, api_key)
        self._model = model
        self.source = f"AI · OpenRouter / {model}"

    async def suggest(
        self, stock: list[BatchView], *, excluded_titles: tuple[str, ...] = ()
    ) -> RecipeSuggestions:
        """Передать модели только необходимые атрибуты продуктов и проверить ответ.

        Args:
            stock: Собственные доступные запасы после прикладной проверки доступа.
            excluded_titles: Уже показанные блюда, которые не следует повторять.

        Returns:
            Предложения рецептов; доступность ингредиентов проверяет прикладной сервис.

        Raises:
            RecognitionFailure: Ошибка провайдера, усечённый или некорректный ответ.
        """
        request = OpenRouterRequest(
            model=self._model,
            messages=(
                SystemMessage(content=recipe_prompt()),
                RecipeInputMessage(content=stock_context(stock, excluded_titles)),
            ),
        )
        return parse_model(await self._api.complete(request), RecipeSuggestions)
