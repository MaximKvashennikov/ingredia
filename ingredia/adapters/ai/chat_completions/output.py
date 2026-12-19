"""Проверка содержимого ответа модели по прикладным схемам."""

import re

from pydantic import BaseModel, ValidationError

from ingredia.adapters.ai.chat_completions.models import VisionCompletion
from ingredia.logging_config import get_logger
from ingredia.recognition.errors import FailureCode, RecognitionFailure
from ingredia.recognition.models import PhotoRecognition

JSON_FENCE = re.compile(r"\x60\x60\x60(?:json)?\s*\n(.*?)\n\x60\x60\x60", re.DOTALL)


def parse_model[T: BaseModel](completion: VisionCompletion, model: type[T]) -> T:
    """Проверить ответ модели, не раскрывая его содержимое при ошибке.

    Args:
        completion: Оболочка с одним вариантом ответа модели.
        model: Тип Pydantic для проверки прикладного JSON.

    Returns:
        Данные, соответствующие указанной схеме.

    Raises:
        RecognitionFailure: Ответ усечён, не завершён или нарушает схему.
    """
    choice = completion.choices[0]
    if choice.finish_reason != "stop":
        reason = choice.finish_reason
        known_reasons = {"length", "tool_calls", "content_filter", "error"}
        get_logger(__name__).warning(
            "AI output incomplete: reason=%s", reason if reason in known_reasons else "other"
        )
        raise RecognitionFailure(FailureCode.INVALID_RESPONSE)
    text = choice.message.content.strip()
    fenced = JSON_FENCE.fullmatch(text)
    content = fenced.group(1) if fenced is not None else text
    try:
        return model.model_validate_json(content)
    except ValidationError as error:
        get_logger(__name__).warning(
            "AI output failed validation: schema=%s error_types=%s",
            model.__name__,
            sorted({item["type"] for item in error.errors()}),
        )
        raise RecognitionFailure(FailureCode.INVALID_RESPONSE) from None


def parse_observations(completion: VisionCompletion) -> PhotoRecognition:
    """Проверить ответ с распознанными покупками.

    Args:
        completion: Оболочка с ответом модели в режиме JSON.

    Returns:
        Список проверенных наблюдений для черновика покупки.

    Raises:
        RecognitionFailure: Ответ не завершён или нарушает схему распознавания.
    """
    return parse_model(completion, PhotoRecognition)
