"""Безопасные категории ошибок распознавания."""

from enum import StrEnum


class FailureCode(StrEnum):
    """Стабильные коды ошибок для сервисов и адаптеров приложения."""

    FORBIDDEN = "forbidden"
    DUPLICATE = "duplicate"
    BUSY = "busy"
    COOLDOWN = "cooldown"
    INVALID_IMAGE = "invalid_image"
    TIMEOUT = "timeout"
    PROVIDER_BUSY = "provider_busy"
    BILLING = "billing"
    UNAVAILABLE = "unavailable"
    CREDENTIALS = "credentials"
    QUOTA = "quota"
    INVALID_RESPONSE = "invalid_response"
    MODEL_UNAVAILABLE = "model_unavailable"
    NO_NEW_RECIPES = "no_new_recipes"


class RecognitionFailure(Exception):
    """Ошибка распознавания с безопасной категорией и диагностическим кодом."""

    def __init__(self, code: FailureCode, provider_code: str | None = None) -> None:
        """Создать прикладную ошибку.

        Args:
            code: Категория отказа, известная приложению.
            provider_code: Очищенный код провайдера, если он доступен.
        """
        self.code = code
        self.provider_code = provider_code
        super().__init__(code.value)
