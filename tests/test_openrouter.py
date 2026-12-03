"""Контракты OpenRouter на синтетических данных без запросов к облачным моделям."""

import asyncio
import json

import httpx
import pytest
from pydantic import SecretStr, ValidationError

from ingredia.adapters.ai.chat_completions.client import MAX_RESPONSE_BYTES
from ingredia.adapters.ai.factory import create_ai_adapters
from ingredia.adapters.ai.openrouter.models import OpenRouterRequest, PriceLimits
from ingredia.logging_config import SecretRedactingFormatter
from ingredia.recipes.models import RecipeSuggestions
from ingredia.recognition.errors import RecognitionFailure
from ingredia.recognition.media import prepare_photo
from ingredia.runtime import run_photo_trial
from ingredia.settings import Settings

KEY = "synthetic-openrouter-key"
MODELS = {
    "vision_model": "test/vision-model",
    "text_model": "test/text-model",
    "recipe_model": "test/recipe-model",
}


def settings(**overrides):
    """Создать конфигурацию без приватного dotenv.

    Args:
        **overrides: Переопределения ключа или моделей OpenRouter.

    Returns:
        Настройки с синтетическим Telegram-токеном и выбранным OpenRouter.
    """
    return Settings(
        _env_file=None,
        telegram={"user": {"token": "123456:TEST", "username": "test_bot"}},
        ai={"openrouter": {"api_key": KEY, **MODELS, **overrides}},
    )


def completion(content, reason="stop"):
    """Сформировать синтетический HTTP-ответ провайдера.

    Args:
        content: Текст ответа модели внутри стандартного envelope.
        reason: Причина завершения генерации.

    Returns:
        HTTP-ответ для MockTransport.
    """
    return httpx.Response(
        200, json={"choices": [{"finish_reason": reason, "message": {"content": content}}]}
    )


def test_openrouter_ports_use_selected_models_and_cost_policy(jpeg, recognition):
    """Проверить три порта, изоляцию контекста и ограничения тарифа.

    Args:
        jpeg: Синтетическая фотография без личных метаданных.
        recognition: Ожидаемые наблюдения продуктов.
    """
    suggestions = RecipeSuggestions.model_validate(
        {
            "recipes": [
                {
                    "title": "Молоко",
                    "servings": 1,
                    "minutes": 5,
                    "ingredients": [{"name": "Молоко", "quantity": 1, "unit": "l"}],
                    "steps": ["Подогрейте молоко"],
                }
            ]
        }
    )

    async def run():
        calls = []

        def handle(request):
            calls.append(request)
            payload = json.loads(request.content)
            assert str(request.url) == "https://openrouter.ai/api/v1/chat/completions"
            assert request.headers["authorization"] == "Bearer " + KEY
            assert payload["provider"] == {
                "allow_fallbacks": False,
                "require_parameters": True,
                "max_price": {"prompt": 0.5, "completion": 2, "image": 0, "request": 0},
            }
            assert payload["response_format"] == {"type": "json_object"}
            assert payload["max_tokens"] == 4096 and payload["stream"] is False
            assert "models" not in payload and "tools" not in payload
            assert "thinking" not in payload and "reasoning_effort" not in payload
            if payload["model"] == MODELS["recipe_model"]:
                assert '"recipes"' in payload["messages"][0]["content"]
                assert "private-batch-id" not in request.content.decode()
                return completion(suggestions.model_dump_json())
            assert '"products"' in payload["messages"][0]["content"]
            return completion(recognition.model_dump_json())

        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            ports = create_ai_adapters(settings().ai, client)
            assert await ports.photo.recognize(prepare_photo(jpeg)) == recognition
            assert await ports.text.recognize_text("Купил молоко") == recognition
            from ingredia.accounts.models import BatchView

            stock = [
                BatchView(
                    id="private-batch-id",
                    name="Молоко",
                    quantity=1,
                    unit="l",
                    expiry=None,
                    expiry_source="unavailable",
                )
            ]
            assert await ports.recipes.suggest(stock) == suggestions
            assert ports.recipes.source == "AI · OpenRouter / " + MODELS["recipe_model"]
        assert len(calls) == 3
        assert [json.loads(call.content)["model"] for call in calls] == list(MODELS.values())
        image = json.loads(calls[0].content)["messages"][1]["content"][1]["image_url"]["url"]
        assert image.startswith("data:image/jpeg;base64,") and "telegram" not in image

    asyncio.run(run())


@pytest.mark.parametrize("missing", ["api_key", *MODELS])
def test_missing_openrouter_configuration_fails_before_telegram(missing, monkeypatch):
    """Не запускать Telegram при неполном выбранном подключении.

    Args:
        missing: Имя отсутствующего поля подключения.
        monkeypatch: Подмена конструктора Telegram без реального запуска.
    """
    import ingredia.runtime as runtime

    def forbidden_bot(**kwargs):
        raise AssertionError("Telegram must not be initialized")

    monkeypatch.setattr(runtime, "Bot", forbidden_bot)

    async def run():
        with pytest.raises(
            (RuntimeError, ValidationError),
            match="AI__OPENROUTER__API_KEY" if missing == "api_key" else missing,
        ):
            async with run_photo_trial(settings(**{missing: None})):
                pytest.fail("Incomplete configuration started Telegram")

    asyncio.run(run())


@pytest.mark.parametrize("key", ["", "   "])
def test_empty_selected_key_fails_without_network(key):
    """Отклонить пустой ключ без запроса к провайдеру.

    Args:
        key: Пустая строка либо строка из пробелов.
    """

    async def run():
        async with httpx.AsyncClient() as client:
            with pytest.raises(RuntimeError, match="AI__OPENROUTER__API_KEY"):
                create_ai_adapters(settings(api_key=key).ai, client)

    asyncio.run(run())


@pytest.mark.parametrize(
    "model",
    [
        "openrouter/auto",
        "openrouter/free",
        "openai/gpt@preset",
        "openai/gpt:online",
        "openai/gpt:batch",
        "https://other.invalid",
    ],
)
def test_automatic_routes_and_modifiers_are_rejected(model):
    """Требовать явный ID модели без пресетов и побочных API-режимов.

    Args:
        model: Недопустимый ID модели или автоматический маршрут.
    """
    with pytest.raises(ValidationError):
        settings(vision_model=model)


def test_paid_and_free_model_ids_are_explicitly_supported():
    """Принимать оплачиваемую модель и бесплатную альтернативу без скрытого выбора."""
    assert (
        settings(vision_model="openai/gpt-4.1-mini").ai.openrouter.vision_model
        == "openai/gpt-4.1-mini"
    )
    assert (
        settings(vision_model="vendor/model:free").ai.openrouter.vision_model == "vendor/model:free"
    )
    with pytest.raises(ValidationError):
        settings(vision_model="")
    assert KEY not in repr(settings())


@pytest.mark.parametrize("field", ["prompt", "completion", "image", "request"])
def test_price_limits_cannot_be_raised(field):
    """Не допускать превышение предельных тарифов в модели запроса.

    Args:
        field: Вид тарифа, для которого пробуется завышенное значение.
    """
    with pytest.raises(ValidationError):
        PriceLimits(**{field: 10})


@pytest.mark.parametrize(
    ("status", "category"),
    [
        (400, "model_unavailable"),
        (401, "credentials"),
        (402, "billing"),
        (403, "credentials"),
        (404, "model_unavailable"),
        (408, "timeout"),
        (413, "invalid_image"),
        (422, "invalid_response"),
        (429, "quota"),
        (502, "provider_busy"),
        (503, "provider_busy"),
        (504, "timeout"),
        (500, "unavailable"),
    ],
)
def test_provider_error_has_no_payload_leak_retry_or_fallback(status, category, caplog):
    """Преобразовать отказ безопасно и выполнить ровно один запрос.

    Args:
        status: HTTP-статус отказа провайдера.
        category: Ожидаемая безопасная категория ошибки.
        caplog: Перехват диагностических сообщений.
    """

    async def run():
        calls = []

        def handle(request):
            calls.append(request)
            return httpx.Response(
                status,
                json={
                    "error": {
                        "code": status,
                        "message": KEY,
                        "metadata": {"raw": "private-payload"},
                    }
                },
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            ports = create_ai_adapters(settings().ai, client)
            with pytest.raises(RecognitionFailure) as error:
                await ports.text.recognize_text("Молоко")
        assert error.value.code == category
        assert KEY not in str(error.value) and "private-payload" not in caplog.text
        assert KEY not in caplog.text and len(calls) == 1
        assert "http_status=" + str(status) in caplog.text

    asyncio.run(run())


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, content=b"not-json"),
        httpx.Response(200, content=b"x" * (MAX_RESPONSE_BYTES + 1)),
        completion('{"products":[],"warnings":[]}', reason="length"),
        completion('{"products":[{"name":"invented"}],"warnings":[]}'),
        completion('{"products":[],"warnings":[],"command":"delete"}'),
        httpx.Response(200, json={"error": {"message": "private-payload", "code": 500}}),
    ],
)
def test_invalid_output_is_rejected_locally(response):
    """Отклонить повреждённый или недопустимый ответ без изменения прикладных данных.

    Args:
        response: Синтетический ответ с нарушением контракта или лимита.
    """

    async def run():
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(lambda request: response)
        ) as client:
            ports = create_ai_adapters(settings().ai, client)
            with pytest.raises(RecognitionFailure, match="invalid_response"):
                await ports.text.recognize_text("Молоко")

    asyncio.run(run())


@pytest.mark.parametrize("kind", ["redirect", "timeout"])
def test_transport_failure_has_no_second_request(kind):
    """Не отправлять ключи по перенаправлению и не повторять таймаут.

    Args:
        kind: Вид транспортного отказа для проверки.
    """

    async def run():
        calls = []

        def handle(request):
            calls.append(request)
            if kind == "timeout":
                raise httpx.ReadTimeout("private-url", request=request)
            return httpx.Response(302, headers={"location": "https://untrusted.invalid"})

        async with httpx.AsyncClient(
            transport=httpx.MockTransport(handle), follow_redirects=True
        ) as client:
            ports = create_ai_adapters(settings().ai, client)
            with pytest.raises(RecognitionFailure):
                await ports.text.recognize_text("Молоко")
        assert len(calls) == 1 and calls[0].url.host == "openrouter.ai"

    asyncio.run(run())


def test_openrouter_key_is_in_central_logging_redaction(monkeypatch):
    """Включить новый ключ в общую конфигурацию маскирования до запуска сервера.

    Args:
        monkeypatch: Подмена запуска сервера и загрузки настроек.
    """
    import logging

    import ingredia.__main__ as entrypoint

    captured = {}
    monkeypatch.setattr(entrypoint, "get_settings", settings)
    monkeypatch.setattr(
        entrypoint, "configure_logging", lambda level, secrets: captured.update(secrets=secrets)
    )
    monkeypatch.setattr(entrypoint.uvicorn, "run", lambda *args, **kwargs: None)
    entrypoint.main()
    assert SecretStr(KEY) in captured["secrets"]
    formatter = SecretRedactingFormatter(
        tuple(secret.get_secret_value() for secret in captured["secrets"])
    )
    record = logging.LogRecord("synthetic", logging.WARNING, "", 0, "Key=" + KEY, (), None)
    assert KEY not in formatter.format(record)


def test_openrouter_nested_environment_and_secret_masking(monkeypatch):
    """Загрузить новые поля через двойной разделитель без раскрытия ключа.

    Args:
        monkeypatch: Изолированные переменные окружения для корневых Settings.
    """
    monkeypatch.setenv("AI__PROVIDER", "openrouter")
    monkeypatch.setenv("AI__OPENROUTER__API_KEY", KEY)
    for field, value in MODELS.items():
        monkeypatch.setenv("AI__OPENROUTER__" + field.upper(), value)
    config = Settings(
        _env_file=None, telegram={"user": {"token": "123456:TEST", "username": "test_bot"}}
    )
    assert config.ai.provider == "openrouter"
    assert config.ai.openrouter.api_key.get_secret_value() == KEY
    assert config.ai.openrouter.vision_model == MODELS["vision_model"]
    assert config.ai.openrouter.text_model == MODELS["text_model"]
    assert config.ai.openrouter.recipe_model == MODELS["recipe_model"]
    assert KEY not in repr(config)


def test_request_cost_policy_is_immutable():
    """Не разрешать менять тарифы или включать fallback после создания запроса."""
    from ingredia.adapters.ai.chat_completions.models import PurchaseTextMessage, SystemMessage

    request = OpenRouterRequest(
        model="openai/gpt-4.1-mini",
        messages=(SystemMessage(content="JSON"), PurchaseTextMessage(content="Молоко")),
    )
    with pytest.raises(ValidationError):
        request.provider.allow_fallbacks = True
    with pytest.raises(ValidationError):
        request.provider.max_price.prompt = 10
