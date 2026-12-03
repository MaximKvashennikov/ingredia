"""Распознавание покупок через OpenRouter без зависимости от Telegram или БД."""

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
from ingredia.adapters.ai.openrouter.client import OpenRouterClient
from ingredia.adapters.ai.openrouter.models import OpenRouterRequest
from ingredia.recognition.media import PreparedPhoto
from ingredia.recognition.models import PhotoRecognition
from ingredia.recognition.prompting import render_prompt


class OpenRouterRecognizer:
    """Реализовать порты фото и текста с отдельными явно выбранными моделями."""

    def __init__(
        self, client: httpx.AsyncClient, api_key: SecretStr, vision_model: str, text_model: str
    ) -> None:
        """Сохранить транспорт и модели без обращения к сети.

        Args:
            client: HTTP-клиент приложения с общим жизненным циклом.
            api_key: Секретный ключ OpenRouter.
            vision_model: Явный ID модели для изображения.
            text_model: Явный ID модели для текстовых покупок.
        """
        self._api = OpenRouterClient(client, api_key)
        self._vision_model = vision_model
        self._text_model = text_model

    async def recognize(self, photo: PreparedPhoto) -> PhotoRecognition:
        """Распознать продукты или чек и проверить ответ по общей прикладной схеме.

        Args:
            photo: Нормализованное изображение без исходных метаданных и Telegram URL.

        Returns:
            Проверенный список наблюдений с признаками необходимости уточнения.

        Raises:
            RecognitionFailure: Провайдер недоступен либо ответ нарушает контракт или лимиты.
        """
        request = OpenRouterRequest(
            model=self._vision_model,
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
        """Распознать свободный список покупок без изменения прикладного контракта.

        Args:
            text: Пользовательский список покупок длиной до 4000 символов.

        Returns:
            Проверенные наблюдения продуктов в общей схеме распознавания.

        Raises:
            RecognitionFailure: Ошибка HTTP или некорректный ответ модели.
        """
        request = OpenRouterRequest(
            model=self._text_model,
            messages=(
                SystemMessage(content=render_prompt("purchase_text")),
                PurchaseTextMessage(content=text),
            ),
        )
        return parse_observations(await self._api.complete(request))
