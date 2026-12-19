# YAFD Chat

Сервис хранит `ticket_messages` в своей PostgreSQL. `author_id` и `ticket_id` — UUID без внешних ключей на другие БД. Из исходников нужны только этот каталог, Python 3.13 и uv. Wheel `yafd-security` с SHA-256 и `uv.lock` включены в поставку.

## Запуск

В новом окружении заполните `.env` по `.env.example`. Укажите адреса Tickets и JWKS, доступные из процесса. Случайный секрет `CHAT_SERVICE_SECRET` должен совпадать с `TICKETS_CHAT_SECRET` в Tickets. Браузеру он не выдаётся.

```sh
uv sync --frozen --python 3.13
uv run alembic upgrade head
uv run alembic check
docker build --target runtime -t yafd-chat:local .
uv run uvicorn yafd_chat.main:create_app --factory --port 8011 --workers 1 --no-access-log --ws wsproto --ws-max-size 1048576
```

`GET /health` показывает состояние процесса. `GET /ready` проверяет схему, JWKS и доступность Tickets. У API нет прямого доступа к БД Auth и Tickets.

## Контракт

* `GET /tickets/{uuid}/messages?limit=30` возвращает массив сообщений в порядке `created_at, id`. Допустимый limit от 1 до 100. Для следующей страницы передайте `skip=30`, затем увеличивайте смещение на размер страницы. Архив доступен для чтения.
* `WS /tickets/{uuid}/ws` принимает `Authorization: Bearer …` в handshake. Токены через query string не принимаются. Для браузера потребуется отдельно согласованный способ передачи авторизации.
* Формат входящего текстового кадра — `{"content":"Привет"}`. Содержимое после удаления внешних пробелов не должно быть пустым. Максимум 5000 символов до обработки. Автор определяется из JWT. После записи в БД подписчики получают `event=new_message` и поля `id, ticket_id, author_id, content, created_at`. Ошибка JSON или валидации даёт `event=error`.
* Для чтения требуются `yafd-chat` и `chat:read`, для WS — `yafd-chat` и `chat:write`. Tickets повторно проверяет `yafd-tickets`, Auth — `yafd-auth`. Требуется один токен с этими audiences. При неизвестном результате синхронного запроса к Tickets доступ закрыт.
* Доступ проверяется при подключении, перед записью и отправкой сообщения каждому получателю, а также каждые `CHAT_RECHECK_SECONDS` (до пяти секунд). Отдельный таймер завершает сессию при exp. После handshake коды 1008 означают отзыв или истечение доступа, 1013 — временный сбой или перегрузку, 1003 — неподдерживаемый тип кадра, 1009 — превышение размера.
* Комнаты живут в одном процессе. У каждого клиента своя очередь на 64 элемента. Несколько реплик разделят аудиторию. До появления межпроцессной рассылки используйте один worker и одну реплику. Пропущенные сообщения сохраняются в БД, автоматического повтора кадров нет.

## Проверки

Укажите `CHAT_TEST_DATABASE_URL` свежей временной БД с суффиксом `_test`.

```sh
CHAT_DATABASE_URL="$CHAT_TEST_DATABASE_URL" uv run alembic upgrade head
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest -vv --cov=yafd_chat --cov-branch --cov-report=term-missing
uv run pre-commit run --all-files
```

Для новых файлов дополнительно используйте `pre-commit run --files`. Вне Git запускайте Ruff, mypy и pytest напрямую.


## Поставка

[Запуск всей системы и совместимые версии](https://github.com/maniakalochka/YetAnotherFlowDesk).
Для самостоятельной сборки нужны Python 3.13, uv и Docker с BuildKit.
В `vendor/` хранится [yafd-security 0.1.0](https://github.com/maniakalochka/YAFD-Security/tree/3bea75707b1768abebd86a69525ce27b9d127a28).
Сборка проверяет `SHA256SUMS`. При обновлении замените wheel и manifest, закрепите версию и путь в `pyproject.toml`, обновите `uv.lock` и повторите интеграционные проверки.
