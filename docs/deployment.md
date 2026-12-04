# Развёртывание через Docker

Первый сервер использует Ubuntu 24.04 LTS, Docker и Docker Compose.
В приложении один процесс с двумя Telegram polling-задачами.
Сборка выполняется отдельно, готовый образ переносится на VPS через SSH.

## Файлы на сервере

- /opt/ingredia/releases/<версия> — исходники конкретного выпуска.
- /opt/ingredia/current — ссылка на работающий выпуск.
- /opt/ingredia/shared/.env — серверные секреты с правами 600.
- /opt/ingredia/backups — резервные копии с доступом только root.
- ingredia_postgres_data — постоянный Docker volume PostgreSQL.

.env в выпуске ссылается на shared/.env. Токены ботов и AI берутся из локальной конфигурации.
Пароль PostgreSQL для сервера генерируется отдельно. Внутренний адрес БД — postgres:5432.
INGREDIA_IMAGE_TAG задаёт тег заранее собранного образа для приложения и миграций.
Секреты не включаются в Git, архив исходников или Docker-образ.

## Запуск и проверка

Выполнять на сервере из каталога текущего выпуска:

```sh
cd /opt/ingredia/current
docker compose -f compose.yaml -f compose.server.yaml up -d --no-build
```

Compose запускает PostgreSQL, применяет миграции и запускает приложение.
При первом переносе существующую БД восстанавливают до первого запуска приложения.
Восстановление допускается в пустую БД, с --exit-on-error и --single-transaction.
Локальные polling-процессы должны быть остановлены: у каждого токена один consumer.

```sh
docker compose -f compose.yaml -f compose.server.yaml ps
curl -fsS http://127.0.0.1:8000/health
curl -fsS http://127.0.0.1:8000/health/admin
```

Ответ ok подтверждает состояние соответствующей polling-задачи.
Он не проверяет качество распознавания, баланс AI или весь пользовательский сценарий.
HTTP и PostgreSQL доступны только через loopback сервера; публичного веб-интерфейса нет.

Контейнеры приложения и БД используют restart: unless-stopped.
Docker должен быть включён через systemctl enable docker.
Остановка командой compose stop сохраняется после перезагрузки до явного запуска.

## Логи и остановка

```sh
cd /opt/ingredia/current
docker compose -f compose.yaml -f compose.server.yaml logs -f --tail=100 app
docker compose -f compose.yaml -f compose.server.yaml stop app
```

Серверный override включает драйвер local с ротацией: до трёх файлов по 10 МБ на контейнер.
В логах не должно быть токенов, секретов и полных пользовательских сообщений.
Не публикуйте вывод compose config без --quiet: он содержит раскрытые значения окружения.
Команда down -v удаляет постоянную БД; для обычной остановки она не нужна.

## Резервная копия

```sh
cd /opt/ingredia/current
umask 077
docker compose -f compose.yaml -f compose.server.yaml exec -T postgres \
  pg_dump -U ingredia -d ingredia --format=custom \
  > /opt/ingredia/backups/ingredia-manual.dump
```

Задавайте уникальное имя для каждой копии. Копии содержат пользовательские данные;
храните их закрыто и периодически проверяйте восстановление в отдельную пустую БД.
Docker volume обеспечивает сохранность при пересоздании контейнера, но не заменяет backup.
Автоматическое резервирование и CI/CD ещё не настроены.

## Небольшой VPS

Для первоначального VPS с 512 МБ RAM добавлены 2 ГБ swap.
Серверная конфигурация уменьшает shared_buffers PostgreSQL до 32 МБ,
max_connections — до 20, work_mem — до 2 МБ, maintenance_work_mem — до 32 МБ.
Сборка выполняется вне VPS. Эти настройки требуют наблюдения под реальной нагрузкой.

## Проверка первого развёртывания

2026-12-04 выполнено ручное развёртывание образа ingredia:4e53130.
Docker 29.1.3 и Compose 2.40.3 установлены из репозитория Ubuntu.
Миграция завершилась успешно; версия схемы — 0005.
Резервная копия локальной БД восстановлена в пустую серверную БД одной транзакцией.
Контейнеры приложения и PostgreSQL достигли состояния healthy.
Проверены оба polling-health endpoint, restart policy и включение Docker при загрузке.
Локальное приложение остановлено, серверные боты используют перенесённые токены.
Живые платные AI-запросы в рамках проверки развёртывания не выполнялись.
