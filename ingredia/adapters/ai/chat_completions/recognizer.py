"""Распознавание фото и текста через совместимый JSON mode."""

from ingredia.adapters.ai.chat_completions.client import ChatCompletionClient
from ingredia.adapters.ai.chat_completions.models import (
    ImagePart,
    ImageURL,
    PurchaseTextMessage,
    SystemMessage,
    TextPart,
    UserMessage,
)
from ingredia.adapters.ai.chat_completions.output import parse_observations
from ingredia.adapters.ai.chat_completions.structured import JsonChatRequest
from ingredia.recognition.media import PreparedPhoto
from ingredia.recognition.models import PhotoRecognition
from ingredia.recognition.prompting import render_prompt


class JsonChatRecognizer:
    """Реализовать порты фото и текста с отдельными явно выбранными моделями."""

    def __init__(
        self,
        api: ChatCompletionClient,
        request_type: type[JsonChatRequest],
        vision_model: str,
        text_model: str,
    ) -> None:
        """Сохранить транспорт и модели без обращения к сети.

        Args:
            api: Клиент конкретного провайдера с доверенным endpoint.
            request_type: Схема JSON-запроса конкретного провайдера.
            vision_model: Явный ID модели для изображения.
            text_model: Явный ID модели для текстовых покупок.
        """
        self._api = api
        self._request_type = request_type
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
        request = self._request_type(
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
        request = self._request_type(
            model=self._text_model,
            messages=(
                SystemMessage(content=render_prompt("purchase_text")),
                PurchaseTextMessage(content=text),
            ),
        )
        return parse_observations(await self._api.complete(request))
