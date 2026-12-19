"""Параметры запроса для моделей Polza.ai."""

from typing import Any

from pydantic import SerializerFunctionWrapHandler, model_serializer

from ingredia.adapters.ai.chat_completions.structured import JsonChatRequest


class PolzaRequest(JsonChatRequest):
    """Задать режим без рассуждений для GPT-5.4 mini на стороне Polza.ai."""

    @model_serializer(mode="wrap")
    def serialize_request(self, serialize: SerializerFunctionWrapHandler) -> dict[str, Any]:
        """Сериализовать запрос с учётом возможностей выбранной модели.

        Args:
            serialize: Стандартный сериализатор полей структуры Chat Completions.

        Returns:
            Тело запроса, включая явный режим рассуждения для GPT-5.4 mini.
        """
        payload: dict[str, Any] = serialize(self)
        if self.model == "openai/gpt-5.4-mini":
            payload["reasoning"] = {"effort": "none"}
        return payload
