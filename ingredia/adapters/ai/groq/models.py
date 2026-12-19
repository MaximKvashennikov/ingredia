"""Форматы структурированного ответа и параметры модели Groq."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from ingredia.adapters.ai.chat_completions.models import (
    PurchaseTextMessage,
    RecipeInputMessage,
    SystemMessage,
    UserMessage,
)
from ingredia.adapters.ai.groq.constants import MODEL
from ingredia.recognition.models import PhotoRecognition

UNSUPPORTED_CONSTRAINTS = frozenset(
    {
        "minimum",
        "maximum",
        "exclusiveMinimum",
        "exclusiveMaximum",
        "multipleOf",
        "minLength",
        "maxLength",
        "pattern",
        "format",
        "minItems",
        "maxItems",
    }
)


def schema_structure(value: Any) -> Any:
    """Удалить ограничения схемы, которые Groq не поддерживает.

    Args:
        value: Узел JSON Schema, полученный из прикладной модели.

    Returns:
        Узел с совместимыми ограничениями и исходной структурой данных.
    """
    if isinstance(value, dict):
        return {
            key: schema_structure(item)
            for key, item in value.items()
            if key not in UNSUPPORTED_CONSTRAINTS
        }
    if isinstance(value, list):
        return [schema_structure(item) for item in value]
    return value


class ObservationSchema(BaseModel):
    """Структурная схема для Groq. Прикладные ограничения проверяются после ответа."""

    name: str = "food_observations"
    strict: Literal[True] = True
    schema_value: dict[str, Any] = Field(
        alias="schema",
        default_factory=lambda: schema_structure(PhotoRecognition.model_json_schema()),
    )


class ResponseFormat(BaseModel):
    """Режим ответа по строгой схеме наблюдений."""

    type: Literal["json_schema"] = "json_schema"
    json_schema: ObservationSchema = Field(default_factory=ObservationSchema)


class JsonObjectFormat(BaseModel):
    """Режим JSON-объекта для мультимодального запроса."""

    type: Literal["json_object"] = "json_object"


class GroqRequest(BaseModel):
    """Одиночный запрос Qwen с ограничением размера ответа."""

    model_config = ConfigDict(extra="forbid")
    model: Literal["qwen/qwen3.8-27b"] = MODEL
    messages: tuple[SystemMessage, UserMessage | PurchaseTextMessage | RecipeInputMessage] = Field(
        repr=False
    )
    reasoning_effort: Literal["none"] = "none"
    response_format: ResponseFormat | JsonObjectFormat = Field(default_factory=ResponseFormat)
    max_completion_tokens: int = Field(default=4096, ge=1, le=4096)
    stream: Literal[False] = False
