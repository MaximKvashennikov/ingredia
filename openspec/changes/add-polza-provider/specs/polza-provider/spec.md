# Polza.ai provider

## ADDED Requirements

### Requirement: Explicit Polza.ai selection

При AI__PROVIDER=polza приложение SHALL использовать собственный ключ Polza.ai и три
отдельно задаваемые модели для фото, текста и рецептов.

#### Scenario: Configured trial
- **WHEN** выбран polza и задан его ключ
- **THEN** все три порта используют Polza.ai, по умолчанию модель openai/gpt-5.4-mini.

#### Scenario: Missing key
- **WHEN** выбран polza без ключа, даже если указан ключ другого провайдера
- **THEN** приложение отклоняет настройку до обращения к Telegram или модели.

### Requirement: Safe structured requests

Запрос SHALL идти на фиксированный HTTPS-endpoint. Нормализованное фото передаётся
как data URL. JSON-ответ SHALL проверяться по прикладной схеме до его использования.
Редиректы и автоматические повторы не выполняются. Секреты и ответы исключаются из логов.

#### Scenario: Provider declines a request
- **WHEN** Polza.ai отклоняет авторизацию, оплату или частоту запросов
- **THEN** приложение возвращает типизированную ошибку и не отправляет повторный запрос.

#### Scenario: Receipt is recognized
- **WHEN** провайдер возвращает завершённый результат распознавания чека
- **THEN** пользователь получает проверенный черновик покупки и отдельно подтверждает сохранение.

### Requirement: Reserve response tokens for extraction

Для GPT-5.4 mini запрос Polza.ai SHALL передавать reasoning.effort=none.
Лимит ответа остаётся 4096 токенов.

#### Scenario: Receipt on a route with reasoning enabled by default
- **WHEN** приложение отправляет фото на GPT-5.4 mini через Polza.ai
- **THEN** отправляется явный запрос отключить рассуждение, сохраняя модель и лимит ответа.
