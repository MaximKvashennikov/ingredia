"""Загрузка версионируемых промптов для распознавания покупок."""

import json
from functools import lru_cache
from importlib.resources import files
from string import Template
from typing import Literal

from ingredia.recognition.models import PhotoRecognition


@lru_cache
def prompt_template(kind: Literal["food_photo", "purchase_text"]) -> Template:
    """Загрузить шаблон из доверенного ресурса приложения.

    Args:
        kind: Вид входа: фотография покупок или текстовый список.

    Returns:
        Закешированный шаблон выбранного сценария.
    """
    resources = {"food_photo": "purchase_photo_v2.txt", "purchase_text": "purchase_text_v1.txt"}
    resource = files("ingredia.recognition").joinpath("prompts", resources[kind])
    return Template(resource.read_text(encoding="utf-8"))


def render_prompt(
    kind: Literal["food_photo", "purchase_text"],
    schema_in_response: bool = False,
) -> str:
    """Сформировать системный промпт из шаблона и схемы распознавания.

    Args:
        kind: Вид входа: фотография покупок или текстовый список.
        schema_in_response: True, если схема передаётся отдельно в response_format.

    Returns:
        Готовая системная инструкция для модели.
    """
    schema = "Структура задана JSON Schema в response_format запроса."
    if not schema_in_response:
        schema = json.dumps(PhotoRecognition.model_json_schema(), ensure_ascii=False)
    return prompt_template(kind).substitute(schema=schema)
