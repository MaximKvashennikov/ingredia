"""Явный выбор облачного AI-провайдера и независимые секреты подключения."""

from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, SecretStr


def explicit_model(value: str) -> str:
    """Отклонить автоматические роутеры вместо явного ID модели.

    Args:
        value: Проверенный по формату идентификатор vendor/model с необязательным :free.

    Returns:
        Явно выбранный ID модели без автоматической подмены.

    Raises:
        ValueError: Выбран встроенный роутер OpenRouter.
    """
    if value.startswith("openrouter/"):
        raise ValueError("Select an explicit model, not an OpenRouter automatic route")
    return value


ModelId = Annotated[
    str,
    Field(min_length=3, max_length=200, pattern=r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+(?::free)?$"),
    AfterValidator(explicit_model),
]


class ProviderCredentials(BaseModel):
    """Хранить отдельный ключ провайдера без требований к неактивным подключениям.

    Attributes:
        api_key: Секретный API-ключ; None допустим для невыбранного провайдера.
    """

    model_config = ConfigDict(extra="forbid")
    api_key: SecretStr | None = None


class OpenRouterSettings(ProviderCredentials):
    """Задать модели портов с GPT-4.1 mini по умолчанию.

    Attributes:
        vision_model: Явный ID модели с поддержкой изображений и JSON mode.
        text_model: Явный ID модели для текстового списка покупок.
        recipe_model: Явный ID модели для подбора рецептов.
    """

    vision_model: ModelId = "openai/gpt-4.1-mini"
    text_model: ModelId = "openai/gpt-4.1-mini"
    recipe_model: ModelId = "openai/gpt-4.1-mini"


class PolzaSettings(ProviderCredentials):
    """Настроить три независимых маршрута Polza.ai с GPT-5.4 mini по умолчанию.

    Attributes:
        vision_model: Модель для фотографий продуктов и чеков.
        text_model: Модель для свободного списка покупок.
        recipe_model: Модель для подбора блюд по запасам.
    """

    vision_model: ModelId = "openai/gpt-5.4-mini"
    text_model: ModelId = "openai/gpt-5.4-mini"
    recipe_model: ModelId = "openai/gpt-5.4-mini"


class AISettings(BaseModel):
    """Выбрать провайдера без автоматического fallback.

    Attributes:
        provider: Единственный провайдер AI-операций; по умолчанию OpenRouter.
        groq: Независимый ключ Groq.
        openrouter: Ключ и явные модели OpenRouter.
        polza: Ключ и явные модели Polza.ai.
    """

    model_config = ConfigDict(extra="forbid")
    provider: Literal["openrouter", "groq", "polza"] = "openrouter"
    groq: ProviderCredentials = Field(default_factory=ProviderCredentials)
    openrouter: OpenRouterSettings = Field(default_factory=OpenRouterSettings)
    polza: PolzaSettings = Field(default_factory=PolzaSettings)
