"""Готовые реализации AI-портов для композиции приложения."""

from dataclasses import dataclass

from ingredia.recipes.service import RecipeGenerator
from ingredia.recognition.service import PhotoRecognizer, TextRecognizer


@dataclass(frozen=True)
class AIAdapters:
    """Собрать реализации независимых прикладных портов.

    Attributes:
        photo: Распознавание фото продуктов и чеков.
        text: Распознавание текстового списка покупок.
        recipes: Подбор рецептов по доступным запасам.
    """

    photo: PhotoRecognizer
    text: TextRecognizer
    recipes: RecipeGenerator
