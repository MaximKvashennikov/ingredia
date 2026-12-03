"""Типизированные запросы OpenRouter с ограничением тарифов и запретом скрытого переключения."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ingredia.adapters.ai.chat_completions.models import (
    PurchaseTextMessage,
    RecipeInputMessage,
    SystemMessage,
    UserMessage,
)
from ingredia.settings.ai import ModelId


class PriceLimits(BaseModel):
    """Ограничить тарифы токенов и запретить дополнительные сборы за запрос и фото.

    Attributes:
        prompt: Максимальная цена входа в USD за миллион токенов.
        completion: Максимальная цена выхода в USD за миллион токенов.
        image: Дополнительная цена изображения; ноль запрещает отдельный сбор.
        request: Максимальная цена одного запроса.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)
    prompt: float = Field(default=0.5, ge=0, le=0.5, allow_inf_nan=False)
    completion: float = Field(default=2, ge=0, le=2, allow_inf_nan=False)
    image: Literal[0] = 0
    request: Literal[0] = 0


class ProviderRouting(BaseModel):
    """Ограничить маршрутизацию одним совместимым endpoint в пределах тарифов.

    Attributes:
        allow_fallbacks: Всегда False; переключение на другой endpoint отключено.
        require_parameters: Требовать поддержку параметров запроса, включая JSON mode.
        max_price: Пределы тарифов; это не суммарный бюджет аккаунта.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)
    allow_fallbacks: Literal[False] = False
    require_parameters: Literal[True] = True
    max_price: PriceLimits = Field(default_factory=PriceLimits)


class JsonObjectFormat(BaseModel):
    """Запросить JSON-объект с дальнейшей обязательной валидацией Pydantic.

    Attributes:
        type: Режим JSON-объекта; схема передаётся в системном промпте.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)
    type: Literal["json_object"] = "json_object"


class OpenRouterRequest(BaseModel):
    """Описать один ограниченный запрос без списка резервных моделей.

    Attributes:
        model: Явный ID модели; автоматические роутеры и пресеты запрещены.
        messages: Системная инструкция и пользовательский контекст без вывода в repr.
        response_format: Режим JSON-объекта.
        provider: Фиксированные ограничения маршрутизации и стоимости.
        max_tokens: Общий верхний предел генерируемого ответа.
        stream: Всегда False; ответ целиком проверяется общим ограниченным транспортом.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)
    model: ModelId
    messages: tuple[SystemMessage, UserMessage | PurchaseTextMessage | RecipeInputMessage] = Field(
        repr=False
    )
    response_format: JsonObjectFormat = Field(default_factory=JsonObjectFormat)
    provider: ProviderRouting = Field(default_factory=ProviderRouting)
    max_tokens: int = Field(default=4096, ge=1, le=4096)
    stream: Literal[False] = False
