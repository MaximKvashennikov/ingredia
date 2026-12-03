"""Безопасное преобразование отказов OpenRouter без записи ответа провайдера."""

from ingredia.logging_config import get_logger
from ingredia.recognition.errors import FailureCode, RecognitionFailure


def provider_failure(status: int, body: bytes) -> RecognitionFailure:
    """Сопоставить HTTP-статус с прикладной ошибкой без раскрытия тела ответа.

    Args:
        status: HTTP-статус неуспешного запроса.
        body: Ответ провайдера; намеренно не анализируется и не попадает в логи.

    Returns:
        Безопасная типизированная ошибка для существующего пользовательского сценария.
    """
    categories = {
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
    }
    category = categories.get(status, FailureCode.UNAVAILABLE)
    get_logger(__name__).warning(
        "OpenRouter request rejected: http_status=%d category=%s", status, category.value
    )
    return RecognitionFailure(category)
