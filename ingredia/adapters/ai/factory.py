"""Композиция AI-адаптеров без зависимости от корневых настроек или Telegram."""

import httpx

from ingredia.adapters.ai.chat_completions.recipes import JsonChatRecipes
from ingredia.adapters.ai.chat_completions.recognizer import JsonChatRecognizer
from ingredia.adapters.ai.chat_completions.structured import JsonChatRequest
from ingredia.adapters.ai.groq import GroqRecognizer
from ingredia.adapters.ai.groq.recipes import GroqRecipeGenerator
from ingredia.adapters.ai.models import AIAdapters
from ingredia.adapters.ai.openrouter import OpenRouterRecognizer
from ingredia.adapters.ai.openrouter.recipes import OpenRouterRecipeGenerator
from ingredia.adapters.ai.polza.client import PolzaClient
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
    credentials = {"openrouter": config.openrouter, "groq": config.groq, "polza": config.polza}
    key = credentials[config.provider].api_key
    if key is None or not key.get_secret_value().strip():
        raise RuntimeError(f"Set AI__{config.provider.upper()}__API_KEY")
    if config.provider == "groq":
        recognizer = GroqRecognizer(client, key)
        return AIAdapters(recognizer, recognizer, GroqRecipeGenerator(client, key))
    if config.provider == "polza":
        api = PolzaClient(client, key)
        polza = config.polza
        recognition = JsonChatRecognizer(api, JsonChatRequest, polza.vision_model, polza.text_model)
        recipes = JsonChatRecipes(api, JsonChatRequest, polza.recipe_model, "Polza.ai")
        return AIAdapters(recognition, recognition, recipes)
    options = config.openrouter
    openrouter_recognition = OpenRouterRecognizer(
        client, key, options.vision_model, options.text_model
    )
    openrouter_recipes = OpenRouterRecipeGenerator(client, key, options.recipe_model)
    return AIAdapters(openrouter_recognition, openrouter_recognition, openrouter_recipes)
