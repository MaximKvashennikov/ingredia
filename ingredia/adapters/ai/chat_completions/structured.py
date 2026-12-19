"""Схема Chat Completions для модели с поддержкой JSON mode."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ingredia.adapters.ai.chat_completions.models import (
    PurchaseTextMessage,
    RecipeInputMessage,
    SystemMessage,
    UserMessage,
)
from ingredia.settings.ai import ModelId


class JsonObjectFormat(BaseModel):
    """Запросить JSON-объект с дальнейшей обязательной валидацией Pydantic.

    Attributes:
        type: Режим JSON-объекта; схема передаётся в системном промпте.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)
    type: Literal["json_object"] = "json_object"


class JsonChatRequest(BaseModel):
    """Описать запрос с ограниченным ответом в виде JSON-объекта.

    Attributes:
        model: Явный ID модели; автоматические роутеры и пресеты запрещены.
        messages: Системная инструкция и пользовательский контекст без вывода в repr.
        response_format: Режим JSON-объекта.
        max_tokens: Общий верхний предел генерируемого ответа.
        stream: Всегда False; ответ целиком проверяется общим ограниченным транспортом.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)
    model: ModelId
    messages: tuple[SystemMessage, UserMessage | PurchaseTextMessage | RecipeInputMessage] = Field(
        repr=False
    )
    response_format: JsonObjectFormat = Field(default_factory=JsonObjectFormat)
    max_tokens: int = Field(default=4096, ge=1, le=4096)
    stream: Literal[False] = False
