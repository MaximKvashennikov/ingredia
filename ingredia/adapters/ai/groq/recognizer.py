"""Распознавание фото и текста через Groq и Qwen."""

import httpx
from pydantic import SecretStr

from ingredia.adapters.ai.chat_completions.models import (
    ImagePart,
    ImageURL,
    PurchaseTextMessage,
    SystemMessage,
    TextPart,
    UserMessage,
)
from ingredia.adapters.ai.chat_completions.output import parse_observations
from ingredia.adapters.ai.groq.client import GroqClient
from ingredia.adapters.ai.groq.models import GroqRequest, JsonObjectFormat
from ingredia.recognition.media import PreparedPhoto
from ingredia.recognition.models import PhotoRecognition
from ingredia.recognition.prompting import render_prompt


class GroqRecognizer:
    """Вернуть проверенные наблюдения для общего сценария добавления покупок."""

    def __init__(self, client: httpx.AsyncClient, api_key: SecretStr) -> None:
        """Подготовить транспорт распознавания Groq.

        Args:
            client: Общий HTTP-клиент приложения.
            api_key: Секретный ключ Groq.
        """
        self._api = GroqClient(client, api_key)

    async def recognize(self, photo: PreparedPhoto) -> PhotoRecognition:
        """Распознать продукты на фотографии через JSON mode.

        Args:
            photo: Нормализованное изображение чека или продуктов.

        Returns:
            Проверенные наблюдения о продуктах.

        Raises:
            RecognitionFailure: Провайдер отклонил запрос либо ответ нарушает схему.
        """
        request = GroqRequest(
            response_format=JsonObjectFormat(),
            messages=(
                SystemMessage(content=render_prompt("food_photo")),
                UserMessage(
                    content=[
                        TextPart(
                            text="Распознай покупки: на фото могут быть продукты или магазинный чек."
                        ),
                        ImagePart(image_url=ImageURL.from_photo(photo)),
                    ]
                ),
            ),
        )
        return parse_observations(await self._api.complete(request))

    async def recognize_text(self, text: str) -> PhotoRecognition:
        """Распознать продукты из свободного текста.

        Args:
            text: Список покупок длиной до 4000 символов.

        Returns:
            Проверенные наблюдения о продуктах.

        Raises:
            RecognitionFailure: Провайдер отклонил запрос либо ответ нарушает схему.
        """
        request = GroqRequest(
            messages=(
                SystemMessage(content=render_prompt("purchase_text", schema_in_response=True)),
                PurchaseTextMessage(content=text),
            )
        )
        return parse_observations(await self._api.complete(request))
