"""Композиция AI-адаптеров без зависимости от корневых настроек или Telegram."""

import httpx

from ingredia.adapters.ai.groq import GroqRecognizer
from ingredia.adapters.ai.groq.recipes import GroqRecipeGenerator
from ingredia.adapters.ai.models import AIAdapters
from ingredia.adapters.ai.openrouter import OpenRouterRecognizer
from ingredia.adapters.ai.openrouter.recipes import OpenRouterRecipeGenerator
from ingredia.settings.ai import AISettings


def create_ai_adapters(config: AISettings, client: httpx.AsyncClient) -> AIAdapters:
    """Создать порты выбранного провайдера без сетевых запросов и fallback.

    Args:
        config: Только настройки AI; по умолчанию выбран OpenRouter.
        client: HTTP-клиент, жизненным циклом которого управляет приложение.

    Returns:
        Реализации портов фото, текста и рецептов выбранного провайдера.

    Raises:
        RuntimeError: У выбранного провайдера отсутствует непустой API-ключ.
    """
    selected = config.openrouter if config.provider == "openrouter" else config.groq
    key = selected.api_key
    if key is None or not key.get_secret_value().strip():
        raise RuntimeError(f"Set AI__{config.provider.upper()}__API_KEY")
    if config.provider == "groq":
        recognizer = GroqRecognizer(client, key)
        return AIAdapters(recognizer, recognizer, GroqRecipeGenerator(client, key))
    options = config.openrouter
    recognition = OpenRouterRecognizer(client, key, options.vision_model, options.text_model)
    recipes = OpenRouterRecipeGenerator(client, key, options.recipe_model)
    return AIAdapters(recognition, recognition, recipes)
