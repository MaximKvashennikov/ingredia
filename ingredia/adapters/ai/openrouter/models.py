"""Типизированные запросы OpenRouter с ограничением тарифов и запретом скрытого переключения."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ingredia.adapters.ai.chat_completions.structured import JsonChatRequest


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


class OpenRouterRequest(JsonChatRequest):
    """Дополнить JSON-запрос политикой маршрутизации OpenRouter."""

    provider: ProviderRouting = Field(default_factory=ProviderRouting)
