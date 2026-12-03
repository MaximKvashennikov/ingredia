"""Load versioned recipe instructions outside provider and Telegram handlers."""

import json
from importlib.resources import files
from string import Template

from ingredia.accounts.models import BatchView
from ingredia.recipes.models import RecipeSuggestions


def recipe_prompt(schema_in_response: bool = False) -> str:
    """Build trusted recipe instructions with the validated response contract."""
    template = files("ingredia.recipes").joinpath("prompts/recipes_v1.txt").read_text("utf-8")
    schema = "Схема задана в response_format."
    if not schema_in_response:
        schema = json.dumps(RecipeSuggestions.model_json_schema(), ensure_ascii=False)
    return Template(template).substitute(schema=schema)


def stock_context(stock: list[BatchView], excluded_titles: tuple[str, ...] = ()) -> str:
    """Сериализовать продукты и уже показанные блюда без идентификаторов пользователя.

    Args:
        stock: Доступные запасы для подбора.
        excluded_titles: Названия ранее показанных блюд для исключения повторов.

    Returns:
        JSON-контекст продуктов с необязательным списком исключений.
    """
    items = [
        row.model_dump(mode="json", include={"name", "quantity", "unit", "expiry", "expiry_source"})
        for row in stock
    ]
    payload = {"stock": items, "excluded_titles": excluded_titles} if excluded_titles else items
    return json.dumps(payload, ensure_ascii=False)
