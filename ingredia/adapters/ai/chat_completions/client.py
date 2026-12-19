"""HTTP-транспорт с ограничением ресурсов и одним запросом на операцию."""

from collections.abc import Callable

import httpx
from pydantic import BaseModel, SecretStr, ValidationError

from ingredia.adapters.ai.chat_completions.models import VisionCompletion
from ingredia.recognition.errors import FailureCode, RecognitionFailure

MAX_RESPONSE_BYTES = 256 * 1024


async def read_bounded(response: httpx.Response) -> bytes:
    """Прочитать ответ в пределах допустимого объёма памяти.

    Args:
        response: Открытый поток HTTP-ответа.

    Returns:
        Декодированные байты тела ответа.

    Raises:
        RecognitionFailure: Тело больше 256 КиБ.
    """
    body = bytearray()
    async for chunk in response.aiter_bytes():
        if len(body) + len(chunk) > MAX_RESPONSE_BYTES:
            raise RecognitionFailure(FailureCode.INVALID_RESPONSE)
        body.extend(chunk)
    return bytes(body)


class ChatCompletionClient:
    """Отправлять запросы Chat Completions с правилами ошибок выбранного провайдера."""

    def __init__(
        self,
        client: httpx.AsyncClient,
        api_key: SecretStr,
        endpoint: str,
        failure: Callable[[int, bytes], RecognitionFailure],
    ) -> None:
        """Настроить транспорт для одного провайдера.

        Args:
            client: Общий HTTP-клиент приложения.
            api_key: Секретный ключ выбранного провайдера.
            endpoint: Доверенный HTTPS-адрес Chat Completions.
            failure: Функция преобразования HTTP-статуса и тела ошибки в прикладную ошибку.
        """
        self._client = client
        self._key = api_key
        self._endpoint = endpoint
        self._failure = failure

    async def complete(self, request: BaseModel) -> VisionCompletion:
        """Отправить один запрос и проверить полноту ответа.

        Args:
            request: Типизированное тело запроса выбранного провайдера.

        Returns:
            Проверенная оболочка с одним ответом модели.

        Raises:
            RecognitionFailure: Сбой сети, отказ API, превышение лимита или неверный ответ.
        """
        try:
            async with self._client.stream(
                "POST",
                self._endpoint,
                json=request.model_dump(mode="json", by_alias=True),
                headers={"Authorization": f"Bearer {self._key.get_secret_value()}"},
                timeout=httpx.Timeout(60, connect=10),
                follow_redirects=False,
            ) as response:
                body = await read_bounded(response)
                if response.status_code != 200:
                    raise self._failure(response.status_code, body)
        except httpx.TimeoutException:
            raise RecognitionFailure(FailureCode.TIMEOUT) from None
        except httpx.HTTPError:
            raise RecognitionFailure(FailureCode.UNAVAILABLE) from None
        try:
            return VisionCompletion.model_validate_json(body)
        except ValidationError:
            raise RecognitionFailure(FailureCode.INVALID_RESPONSE) from None
