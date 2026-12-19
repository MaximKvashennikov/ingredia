# OpenRouter provider

## Purpose

Добавить отдельный AI-провайдер с контролем тарифов без изменения прикладных портов и старых
подключений.

## ADDED Requirements

### Requirement: Explicit provider configuration

Система SHALL принимать AI__PROVIDER=openrouter с отдельным SecretStr-ключом и тремя явными
моделями для фото, текста и рецептов с default openai/gpt-4.1-mini. Неполная выбранная конфигурация
SHALL отклоняться
до инициализации Telegram. Неактивный провайдер SHALL не требовать ключа или моделей.
При отсутствии AI__PROVIDER значение по умолчанию SHALL быть openrouter.

#### Scenario: Default provider
- **WHEN** AI__PROVIDER не задан
- **THEN** используется OpenRouter; наличие только Groq-ключа не меняет этот выбор.

#### Scenario: Missing selected configuration
- **WHEN** выбран openrouter без ключа или одной модели
- **THEN** запуск отклоняется без запросов к Telegram или облачной модели.

#### Scenario: Inactive OpenRouter
- **WHEN** явно выбран groq без OpenRouter-ключа
- **THEN** прежний набор портов создаётся с прежними параметрами.

### Requirement: Explicit models and bounded tariffs

OpenRouter SHALL принимать только явные ID моделей без роутеров, пресетов и модификаторов.
Каждый запрос SHALL задавать max_price: вход не более $0.50/M, выход не более $2/M,
без отдельных сборов за фото или запрос. Политика SHALL быть неизменяемой.
Allow_fallbacks SHALL быть false, require_parameters SHALL быть true.
Массив резервных моделей SHALL отсутствовать. Эти пределы SHALL не выдаваться за общий бюджет $10.

#### Scenario: Automatic route or preset
- **WHEN** указаны openrouter/free, openrouter/auto, пресет или побочный режим :batch/:online
- **THEN** конфигурация отклоняется до отправки запроса.

#### Scenario: Affordable paid model
- **WHEN** явно выбрана openai/gpt-4.1-mini
- **THEN** запрос допускается с ограничением тарифов и лимитом ответа 4096 токенов.

#### Scenario: Excessive price
- **WHEN** цена endpoint превышает max_price или код пытается увеличить допустимые пределы
- **THEN** запрос не маршрутизируется к дорогому endpoint, изменение политики отклоняется.

#### Scenario: Quota or unavailable model
- **WHEN** выбранный endpoint отвечает отказом или исчерпана квота
- **THEN** возвращается безопасная ошибка, другой запрос или провайдер не вызывается.

### Requirement: Shared domain contracts

OpenRouter SHALL реализовать PhotoRecognizer, TextRecognizer и RecipeGenerator.
Фото SHALL передаваться как нормализованный data URL. JSON mode SHALL сопровождаться
локальной проверкой завершения ответа, размера и доменной схемы Pydantic.

#### Scenario: Successful inputs
- **WHEN** обрабатываются фото чека/продуктов, текст покупок или запасы для рецепта
- **THEN** выбирается соответствующая модель, результат соответствует существующему порту.

#### Scenario: Invalid output
- **WHEN** ответ усечён, превышает лимит, содержит неверный JSON или нарушает доменную схему
- **THEN** данные отклоняются без раскрытия содержимого ответа или изменения запасов.

### Requirement: Safe transport and diagnostics

Ключ SHALL использоваться только для фиксированного HTTPS-endpoint и маскироваться в логах.
Транспорт SHALL не следовать перенаправлениям и не выполнять автоматических повторов.
Тела ошибок и пользовательские данные SHALL не попадать в диагностические сообщения.

#### Scenario: Redirect timeout and private body
- **WHEN** endpoint отвечает перенаправлением, таймаутом или ошибкой с секретами в тексте
- **THEN** выполняется не более одного запроса; логи содержат только безопасную категорию и статус.

### Requirement: Grouped independent AI adapters

Все AI-адаптеры SHALL находиться в ingredia/adapters/ai с отдельными пакетами провайдеров
и общим chat_completions. Прикладные сервисы SHALL зависеть от портов; Telegram SHALL
не выбирать облачную реализацию. Groq SHALL сохранять прежнее поведение; прямой Z.ai SHALL
отсутствовать.

#### Scenario: Existing provider regression
- **WHEN** выполняются контрактные тесты Groq и OpenRouter после переноса
- **THEN** оба оставшихся провайдера реализуют общие порты; Groq сохраняет прежний контракт.


### Requirement: Small composition boundary

Фабрика SHALL принимать только AISettings и общий HTTP-клиент и возвращать AIAdapters.
Настройки SHALL отклонять значение zai. Отдельный change add-polza-provider описывает Polza.ai.
Z.ai-ключ SHALL отсутствовать в env-шаблоне, локальных настройках и runtime-маскировании.

#### Scenario: Removed direct provider
- **WHEN** задаётся AI__PROVIDER=zai
- **THEN** конфигурация отклоняется до сетевого подключения; скрытого переключения нет.
