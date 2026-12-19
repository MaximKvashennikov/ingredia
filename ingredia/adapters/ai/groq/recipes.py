"""Подбор рецептов через выбранную модель Groq."""

import httpx
from pydantic import SecretStr

from ingredia.accounts.models import BatchView
from ingredia.adapters.ai.chat_completions.models import RecipeInputMessage, SystemMessage
from ingredia.adapters.ai.chat_completions.output import parse_model
from ingredia.adapters.ai.groq.client import GroqClient
from ingredia.adapters.ai.groq.constants import MODEL
from ingredia.adapters.ai.groq.models import (
    GroqRequest,
    ObservationSchema,
    ResponseFormat,
    schema_structure,
)
from ingredia.recipes.models import RecipeSuggestions
from ingredia.recipes.prompting import recipe_prompt, stock_context


class GroqRecipeGenerator:
    """Подобрать рецепты одним запросом со структурированным ответом."""

    source = f"AI · Groq / {MODEL}"

    def __init__(self, client: httpx.AsyncClient, key: SecretStr) -> None:
        """Подготовить транспорт для подбора блюд.

        Args:
            client: HTTP-клиент, которым управляет приложение.
            key: Секретный ключ Groq.
        """
        self._api = GroqClient(client, key)

    async def suggest(
        self, stock: list[BatchView], *, excluded_titles: tuple[str, ...] = ()
    ) -> RecipeSuggestions:
        """Сформировать новые предложения, исключая уже показанные названия.

        Args:
            stock: Доступные запасы пользователя.
            excluded_titles: Блюда, которые не следует повторять.

        Returns:
            Проверенные предложения для дальнейшей оценки доступности ингредиентов.
        """
        request = GroqRequest(
            messages=(
                SystemMessage(content=recipe_prompt(schema_in_response=True)),
                RecipeInputMessage(content=stock_context(stock, excluded_titles)),
            ),
            response_format=ResponseFormat(
                json_schema=ObservationSchema(
                    name="recipe_suggestions",
                    schema=schema_structure(RecipeSuggestions.model_json_schema()),
                )
            ),
        )
        return parse_model(await self._api.complete(request), RecipeSuggestions)
