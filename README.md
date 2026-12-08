# Find Job API

Бэкенд для агрегатора вакансий и заказов с разных площадок (hh, habr, kwork, fl и других). Собирает данные в единую БД и отдаёт их наружу через REST API: с фильтрами, сортировкой, пагинацией и базовой аналитикой по вовлечённости.

Проект писался с нуля как асинхронный сервис на FastAPI и SQLAlchemy, с прицелом на то, чтобы его было легко расширять: репозитории переиспользуют общие хелперы (пагинация, подсчёт, сортировка), а не копируют одну и ту же логику в каждом файле.

## Скриншоты

Автодокументация Swagger, которую FastAPI генерирует сама по OpenAPI-схеме.

**Общий вид разделов API**
![Обзор API](docs/screenshots/01-overview.jpg)

**Заказы и профили**
![Orders и Profiles](docs/screenshots/02-orders-profiles.jpg)

**Поиск вакансий с полным описанием фильтров**
![Vacancies search](docs/screenshots/03-vacancies-search.jpg)

**Реальный запрос и ответ сервера**
![Пример запроса](docs/screenshots/04-live-request.jpg)

## Что умеет API

- Полный CRUD по вакансиям, заказам, профилям, навыкам и пользователям.
- Поиск с фильтрами: по названию, зарплате/цене, формату, грейду, площадке, компании и так далее. Фильтры необязательные, можно комбинировать любые.
- Пагинация с общим количеством найденного (`total`, `limit`, `offset`), а не просто голый список.
- Сортировка по колонкам и по вовлечённости: можно отсортировать вакансии по количеству просмотров или по CTR, не только по зарплате.
- Записи без значения (например, вакансии без зарплаты) корректно исключаются из выдачи при сортировке по этому полю, а не вылезают вперёд как "самые дешёвые".
- Привязка навыков к профилю (добавить/убрать), с учётом повторных вызовов без ошибок.
- История активности пользователя: какие события он совершал (просмотры, клики, поиск) и когда.
- Список площадок отдельно для вакансий и отдельно для заказов.
- Аналитика: топ навыков, топ компаний по количеству вакансий, вовлечённость по конкретной вакансии или заказу (просмотры, клики, CTR).
- `/health` с реальной проверкой соединения с базой, а не просто "сервис жив".

## Технологии

| Слой | Что используется |
|---|---|
| Язык | Python 3.12 |
| API | FastAPI 0.141, Pydantic v2 |
| База данных | PostgreSQL, SQLAlchemy 2.0 (async, asyncpg) |
| Миграции | Alembic |
| Контейнеризация | Docker, Docker Compose |
| CI/CD | GitHub Actions (деплой на пуш в ветку `dev`) |

## Архитектура

Три слоя, у каждого своя ответственность:

```
routers/        HTTP-слой: принимает запрос, валидирует входные параметры, вызывает репозиторий
repositories/    доступ к данным: строит SQL-запросы через SQLAlchemy, ничего не знает про HTTP
schemas/         Pydantic-схемы: что приходит в запросе и что уходит в ответе
db/models/       ORM-модели таблиц
```

Общая логика (пагинация, сортировка, подсчёт количества) вынесена в `BaseRepository`, а не продублирована в каждом репозитории. Конкретные репозитории (`VacancyRepository`, `OrderRepository` и остальные) достраивают поверх неё только то, что специфично для своей таблицы.

## API

Полная интерактивная документация доступна на `/docs` (Swagger UI) и `/redoc` после запуска.

| Ресурс | Эндпоинты |
|---|---|
| Вакансии | `GET /vacancies`, `GET /vacancies/search`, `GET /vacancies/by-skills`, `GET /vacancies/platforms`, `GET /vacancies/{id}`, `POST /vacancies`, `PUT /vacancies/{id}`, `DELETE /vacancies/{id}` |
| Заказы | `GET /orders`, `GET /orders/search`, `GET /orders/platforms`, `GET /orders/{id}`, `POST /orders`, `PUT /orders/{id}`, `DELETE /orders/{id}` |
| Профили | `GET /profiles`, `GET /profiles/by-user/{user_id}`, `GET /profiles/{id}`, `POST /profiles`, `PUT /profiles/{id}`, `POST /profiles/{id}/skills/{skill_id}`, `DELETE /profiles/{id}/skills/{skill_id}`, `DELETE /profiles/{id}` |
| Пользователи | `GET /users`, `GET /users/{id}`, `GET /users/{id}/events`, `POST /users`, `PUT /users/{id}`, `DELETE /users/{id}` |
| Авторизация | `POST /auth/login`, `POST /auth/refresh`, `POST /auth/logout`, `GET /auth/me` |
| Устройства и push-уведомления | `GET /admin/device-tokens`, `POST /admin/device-tokens` (только администратор) |
| Импорт вакансий | `POST /internal/vacancies/imported`, `POST /internal/vacancies/import-completed` (служебный токен парсера) |
| Навыки | `GET /skills`, `GET /skills/{id}`, `POST /skills`, `PUT /skills/{id}`, `DELETE /skills/{id}` |
| События | `POST /events`, `GET /events/orders-views`, `GET /events/vacancies-views` |
| Аналитика | `GET /analytics/top-skills`, `GET /analytics/top-companies`, `GET /analytics/vacancies/{id}`, `GET /analytics/orders/{id}` |
| Статус | `GET /health` |

### Права доступа

Токен передаётся заголовком `Authorization: Bearer <access_token>` (получить: `POST /auth/login`).

| Ресурс | Открыто всем | Только админ | Только сам пользователь |
|---|---|---|---|
| Вакансии | все `GET` | `POST`, `PUT`, `DELETE` | |
| Заказы | все `GET` | `POST`, `PUT`, `DELETE` | |
| Навыки | все `GET` | `POST`, `PUT`, `DELETE` | |
| Пользователи | `POST /users` (регистрация) | `GET /users`, `GET /users/{id}/events`, `PUT`, `DELETE` | `GET /users/{id}` |
| Профили | `GET /profiles/by-user/{user_id}` | | владелец профиля: `PUT /profiles/{id}` и все операции с навыками профиля (включая `GET`) |
| События | `GET` | | `POST /events` (пользователь берётся из токена) |

Без токена — `401`, с токеном без нужных прав — `403`. Администратором пользователя можно сделать только напрямую в БД:
`UPDATE users SET role = 'ADMIN' WHERE email = '...';`

### Push-уведомления

`GET /admin/device-tokens` возвращает зарегистрированные установки с полями `installation_id`, `token`, `platform` и `device_model`. `POST /admin/device-tokens` принимает `{"text":"Текст уведомления"}` и отправляет push с заголовком `FindJob` всем зарегистрированным установкам. Ответ содержит `total`, `accepted` и `failed`. `accepted` означает, что Firebase принял сообщение к отправке.

Для рассылки укажи JSON ключа сервисного аккаунта проекта Flutter в переменной `FIREBASE_SERVICE_ACCOUNT_JSON` и включи Firebase Cloud Messaging API в этом проекте. Compose передаёт переменную в контейнер API. Если список устройств пуст, POST возвращает нулевые счётчики. Если устройства есть, а ключ отсутствует или его не удалось загрузить, POST возвращает `503`. [Настройка Firebase Admin SDK](https://firebase.google.com/docs/admin/setup)

### Push о новых вакансиях

После фиксации импорта парсер отправляет `POST /internal/vacancies/imported` с заголовком
`Authorization: Bearer <PARSER_API_TOKEN>`. Пример тела запроса:

```json
{"run_id":"8fedc6d9-09b5-48ea-9fd6-526aa4e4cb49","batch_id":"9e4b31df-5a3f-4f77-8da5-db6f0b884f20","source":"hh","vacancy_ids":[6784,6785,6786]}
```

Передаются внутренние ID только новых вакансий, от 1 до 500 за запрос. Порядок и дубликаты ID
игнорируются. Во всех пачках одного прогона используется общий `run_id`. У каждой пачки
свой `batch_id`, который сохраняется при повторе. После получения `202` для всех пачек
парсер отправляет `POST /internal/vacancies/import-completed` с тем же заголовком:

```json
{"run_id":"8fedc6d9-09b5-48ea-9fd6-526aa4e4cb49","status":"completed"}
```

При ошибке передаётся `status: "failed"`. Оба статуса запускают обработку уже принятых пачек.
Одинаковые повторы возвращают `202`, конфликт данных или новая пачка после закрытия прогона
возвращают `409`. Без действующего служебного секрета оба маршрута возвращают `401`.

Если в прогоне есть новые вакансии, обработчик создаёт одну сводку на пользователя с активными
устройствами. Число подходящих считается по алгоритму `/recommendations/me/activity` со строгим
порогом `score > 0.75`. Новые вакансии вне индекса преобразуются тем же TF‑IDF-векторизатором.
Заголовок push — «Новые вакансии», в теле две строки с числом подходящих и общим числом вакансий.
В `data` передаются строковые `type: "vacancy_summary"`, `run_id`, `matched_count` и `total_count`.
Временные ошибки FCM повторяются с задержкой, до четырёх попыток на
устройство. Если процесс остановится после приёма сообщения Firebase, но до фиксации
результата в PostgreSQL, уведомление может прийти повторно.

Для маршрута задай один и тот же `PARSER_API_TOKEN` на стороне API и парсера. Для деплоя
через GitHub Actions добавь секрет `PARSER_API_TOKEN`. Для отправки обработчику также нужны
`FIREBASE_SERVICE_ACCOUNT_JSON` и параметры доступа к PostgreSQL, как у API.

Docker Compose запускает `vacancy-notification-worker` после запуска API и применения миграций.
Проверить его журнал можно через `docker compose logs -f vacancy-notification-worker`.
Для ручного запуска после обновления схемы:

```bash
python -m app.scripts.vacancy_notification_worker
```

## Запуск

### Через Docker (проще всего)

```powershell
git clone https://github.com/LastCoolFish/find_job_API
cd find_job_API
$env:DB_USER = 'имя пользователя PostgreSQL'
$env:DB_PASSWORD = 'пароль PostgreSQL'
$env:DB_NAME = 'имя базы данных'
$env:SECRET_KEY = 'секретный ключ для токенов'
docker compose up -d --build
```

Файл `.env` необязателен. Docker Compose берёт настройки из переменных текущей оболочки или из `.env`, если он есть. В Linux и macOS переменные задаются через `export`. Контейнер PostgreSQL должен быть доступен под именем `find_job_postgres` в сети `find_job_network`.

API поднимется на `http://localhost:8000`, документация на `http://localhost:8000/docs`.

При запуске через Compose API создаёт схему в пустой базе или применяет миграции Alembic к существующей. Если каталог вакансий пуст, API запускается без индекса рекомендаций. После загрузки вакансий индекс можно построить и загрузить в работающий сервис так:

```bash
docker compose exec api python -m app.scripts.retraining_tfidf
docker compose restart api
```

### Локально, без Docker

```bash
python -m venv .venv
.venv/Scripts/activate      # на Windows, на Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
alembic upgrade head
uvicorn main:app --reload
```

## CI/CD

При пуше в ветку `dev` GitHub Actions сам заходит на тестовый сервер по SSH и разворачивает свежую версию: подтягивает код и пересобирает контейнер через `docker compose up -d --build`. Файл workflow лежит в `.github/workflows/deploy-dev.yml`.

## Структура проекта

```
find_job_API/
├── alembic/              миграции базы данных
├── db/
│   └── models/           ORM-модели (SQLAlchemy)
├── repositories/         доступ к данным
├── routers/              HTTP-эндпоинты
├── schemas/              Pydantic-схемы запросов и ответов
├── docker-compose.yml
├── Dockerfile
└── main.py                точка входа FastAPI
```

## Что дальше

Часть задуманного уже есть (модели `User`, `Profile`, `Event` изначально закладывались под это), часть ещё в работе:

- Рекомендации вакансий под профиль, на основе навыков и желаемой зарплаты/формата.
- Похожие вакансии по пересечению навыков.
- Валидация бизнес-правил на уровне Pydantic (например, допустимый диапазон грейда), а не только на уровне базы данных.
- Понятные коды ответов при нарушении уникальности (409 вместо голого 500).
