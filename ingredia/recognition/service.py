"""Прикладная координация распознавания фото и текста."""

import asyncio
from collections.abc import Awaitable, Callable
from time import monotonic
from typing import Protocol

from ingredia.logging_config import get_logger
from ingredia.recognition.errors import FailureCode, RecognitionFailure
from ingredia.recognition.media import PreparedPhoto, prepare_photo
from ingredia.recognition.models import PhotoRecognition
from ingredia.recognition.policy import TrialAdmission


class PhotoRecognizer(Protocol):
    """Интерфейс провайдера распознавания фотографий."""

    async def recognize(self, photo: PreparedPhoto) -> PhotoRecognition:
        """Распознать покупки по подготовленной фотографии.

        Args:
            photo: Проверенное нормализованное изображение.

        Returns:
            Наблюдения, соответствующие схеме распознавания.

        Raises:
            RecognitionFailure: Провайдер недоступен либо ответ нарушает контракт.
        """
        ...


class TextRecognizer(Protocol):
    """Интерфейс провайдера распознавания текстовых списков."""

    async def recognize_text(self, text: str) -> PhotoRecognition:
        """Распознать покупки из текста для последующего подтверждения.

        Args:
            text: Свободный список покупок пользователя.

        Returns:
            Наблюдения, соответствующие схеме распознавания.

        Raises:
            RecognitionFailure: Провайдер недоступен либо ответ нарушает контракт.
        """
        ...


class PhotoTrial:
    """Координировать допуск, подготовку входа и распознавание."""

    def __init__(
        self,
        recognizer: PhotoRecognizer,
        allowed_user_ids: frozenset[int] | None,
        cooldown_seconds: float = 15,
        clock: Callable[[], float] = monotonic,
        text_recognizer: TextRecognizer | None = None,
        admission: TrialAdmission | None = None,
    ) -> None:
        """Настроить провайдеры и ограничения распознавания.

        Args:
            recognizer: Провайдер для фотографий покупок.
            allowed_user_ids: Разрешённые пользователи или None для открытого доступа.
            cooldown_seconds: Минимальный промежуток между попытками, в секундах.
            clock: Монотонные часы для ограничения частоты запросов.
            text_recognizer: Провайдер для списков покупок или None, если текст отключён.
            admission: Готовая политика допуска или None для создания локальной.
        """
        self._recognizer = recognizer
        self._text_recognizer = text_recognizer
        self._admission = admission or TrialAdmission(allowed_user_ids, cooldown_seconds, clock)

    async def process(
        self,
        user_id: int,
        message_id: int,
        load_photo: Callable[[], Awaitable[bytes]],
    ) -> PhotoRecognition:
        """Загрузить, подготовить и распознать допущенную фотографию.

        Args:
            user_id: Проверенный идентификатор отправителя.
            message_id: Идентификатор события для защиты от повторов.
            load_photo: Функция отложенной загрузки изображения после проверки допуска.

        Returns:
            Проверенные наблюдения по фотографии.

        Raises:
            RecognitionFailure: Нарушен допуск или лимит, либо распознавание завершилось ошибкой.
        """
        try:
            with self._admission.admit(user_id, message_id):
                async with asyncio.timeout(75):
                    data = await load_photo()
                    photo = await asyncio.to_thread(prepare_photo, data)
                    get_logger(__name__).info(
                        "Photo prepared: event=%d normalized_bytes=%d",
                        message_id,
                        len(photo.data),
                    )
                    return await self._recognizer.recognize(photo)
        except TimeoutError:
            raise RecognitionFailure(FailureCode.TIMEOUT) from None

    async def process_text(self, user_id: int, message_id: int, text: str) -> PhotoRecognition:
        """Распознать список с теми же ограничениями допуска, что и у фото.

        Args:
            user_id: Проверенный идентификатор отправителя.
            message_id: Идентификатор события для защиты от повторов.
            text: Непустой текст покупок длиной до 4000 символов.

        Returns:
            Проверенные наблюдения по тексту.

        Raises:
            RecognitionFailure: Текст отключён, неверен, недопущен либо провайдер вернул ошибку.
        """
        if self._text_recognizer is None:
            raise RecognitionFailure(FailureCode.UNAVAILABLE)
        if not text.strip() or len(text) > 4000:
            raise RecognitionFailure(FailureCode.INVALID_RESPONSE)
        try:
            with self._admission.admit(user_id, message_id):
                async with asyncio.timeout(75):
                    return await self._text_recognizer.recognize_text(text)
        except TimeoutError:
            raise RecognitionFailure(FailureCode.TIMEOUT) from None
