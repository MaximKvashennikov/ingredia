"""Транспорт Polza.ai для Chat Completions."""

import httpx
from pydantic import SecretStr

from ingredia.adapters.ai.chat_completions.client import ChatCompletionClient
from ingredia.logging_config import get_logger
from ingredia.recognition.errors import FailureCode, RecognitionFailure

ENDPOINT = "https://polza.ai/api/v1/chat/completions"


def provider_failure(status: int, body: bytes) -> RecognitionFailure:
    """Отобразить ошибку API без вывода текста ответа.

    Args:
        status: HTTP-статус неуспешного запроса.
        body: Ответ провайдера, исключённый из диагностики.

    Returns:
        Типизированная ошибка приложения с HTTP-статусом для диагностики.
    """
    category = {
        400: FailureCode.MODEL_UNAVAILABLE,
        401: FailureCode.CREDENTIALS,
        402: FailureCode.BILLING,
        403: FailureCode.CREDENTIALS,
        404: FailureCode.MODEL_UNAVAILABLE,
        408: FailureCode.TIMEOUT,
        413: FailureCode.INVALID_IMAGE,
        422: FailureCode.INVALID_RESPONSE,
        429: FailureCode.QUOTA,
        502: FailureCode.PROVIDER_BUSY,
        503: FailureCode.PROVIDER_BUSY,
        504: FailureCode.TIMEOUT,
    }.get(status, FailureCode.UNAVAILABLE)
    get_logger(__name__).warning(
        "Polza.ai request rejected: http_status=%d category=%s", status, category.value
    )
    return RecognitionFailure(category, str(status))


class PolzaClient(ChatCompletionClient):
    """Отправлять запросы на фиксированный endpoint Polza.ai."""

    def __init__(self, client: httpx.AsyncClient, api_key: SecretStr) -> None:
        """Передать ключ и HTTP-клиент общему транспорту.

        Args:
            client: HTTP-клиент приложения.
            api_key: Секретный ключ Polza.ai.
        """
        super().__init__(client, api_key, ENDPOINT, provider_failure)
