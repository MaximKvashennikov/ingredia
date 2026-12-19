"""Подбор рецептов через совместимый JSON mode."""

from ingredia.accounts.models import BatchView
from ingredia.adapters.ai.chat_completions.client import ChatCompletionClient
from ingredia.adapters.ai.chat_completions.models import RecipeInputMessage, SystemMessage
from ingredia.adapters.ai.chat_completions.output import parse_model
from ingredia.adapters.ai.chat_completions.structured import JsonChatRequest
from ingredia.recipes.models import RecipeSuggestions
from ingredia.recipes.prompting import recipe_prompt, stock_context


class JsonChatRecipes:
    """Сформировать предложения без списания запасов и скрытого fallback.

    Attributes:
        source: Подпись провайдера и модели для сохранённого снимка рецепта.
    """

    def __init__(
        self,
        api: ChatCompletionClient,
        request_type: type[JsonChatRequest],
        model: str,
        provider: str,
    ) -> None:
        """Сохранить транспорт и модель для генерации рецептов.

        Args:
            api: Клиент конкретного провайдера с доверенным endpoint.
            request_type: Схема JSON-запроса конкретного провайдера.
            model: Явный ID модели для рецептов.
            provider: Название провайдера для атрибуции результата.
        """
        self._api = api
        self._request_type = request_type
        self._model = model
        self.source = f"AI · {provider} / {model}"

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
        request = self._request_type(
            model=self._model,
            messages=(
                SystemMessage(content=recipe_prompt()),
                RecipeInputMessage(content=stock_context(stock, excluded_titles)),
            ),
        )
        return parse_model(await self._api.complete(request), RecipeSuggestions)
