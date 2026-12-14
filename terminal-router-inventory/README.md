# Учет терминалов и маршрутизаторов

Отдельный API-проект на FastAPI с асинхронным SQLAlchemy и PostgreSQL. Структура следует подходу исходного проекта: HTTP-роутер, сервисный слой, репозиторий, схемы и миграции Alembic.

## Возможности

- Добавление, просмотр, изменение и удаление устройств.
- Типы устройств: `terminal` и `router`.
- Учет инвентарного и серийного номеров, производителя, модели, цены, статуса, местоположения, ответственного, IP-адреса и примечаний.
- Фильтрация списка по типу и статусу.
- Проверка уникальности инвентарного и серийного номеров.
- Учет поставок и их позиций с количеством и ценой за единицу.
- Складской остаток и стоимость остатка; выдача со склада, возврат и история операций.
- Персональная выдача зарегистрированного устройства с датой и получателем.
- Вход через Google OAuth 2.0; защищенные API-маршруты принимают JWT Bearer token.
- PostgreSQL для запуска через Docker Compose; SQLite можно использовать локально для разработки.

## Запуск через Docker Compose

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Заполните в `.env` значения `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` и `SECRET_KEY`. В Google Cloud Console должен быть разрешен URI `http://localhost:8000/auth/google/callback` (тот же callback, что используется в `handlers`). Сгенерировать ключ можно командой:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(64))"
```

Затем запустите:

```powershell
docker compose up --build -d
```

После запуска API доступно на `http://localhost:8000`, интерактивная документация — на `http://localhost:8000/docs`. При старте контейнера применяются миграции Alembic.

Для входа откройте `http://localhost:8000/auth/google/login` в браузере. После Google callback вернет JSON с `access_token`. Передавайте его в заголовке `Authorization: Bearer <access_token>`; в Swagger UI можно нажать **Authorize** и вставить токен. `GET /health` и endpoints `/auth/google/*` остаются публичными; endpoints устройств, поставок, выдачи и баланса требуют входа. Все вошедшие пользователи имеют одинаковые права.

## Локальный запуск

Требуются Python 3.12+ и Poetry. Скопируйте `.env.example` в `.env`, запустите PostgreSQL и создайте базу с настройками из `DATABASE_URL`, затем выполните:

```powershell
poetry install
poetry run alembic upgrade head
poetry run uvicorn app.main:app --reload --port 8000
```

Для локальной разработки без PostgreSQL задайте в `.env`:

```dotenv
DATABASE_URL=sqlite+aiosqlite:///./inventory.db
```

## API

- `GET /devices?device_type=router&status=active` — список устройств с фильтрами.
- `POST /devices` — регистрация устройства.
- `GET /devices/{device_id}` — карточка устройства.
- `PATCH /devices/{device_id}` — частичное обновление.
- `DELETE /devices/{device_id}` — удаление.
- `POST /devices/{device_id}/issue` — выдать конкретное устройство; поля `issued_to`, `issued_at` и необязательный `supply_item_id`.
- `POST /devices/{device_id}/return` — оформить возврат устройства на склад.
- `GET /supplies` — список поставок.
- `POST /supplies` — создать поставку с позициями.
- `GET /supplies/{supply_id}`, `PATCH /supplies/{supply_id}`, `DELETE /supplies/{supply_id}` — получить, изменить или удалить поставку.
- `POST /supplies/{supply_id}/items` — добавить позицию; `GET`/`PATCH`/`DELETE /supply-items/{item_id}` — получить, изменить или удалить ее.
- `GET /stock/balance` — общее количество невыданных устройств и сумма их цен, с разбивкой по типу.
- `GET /stock/supplies/balance` — остатки и стоимость по позициям поставок.
- `GET /stock/issues`, `POST /stock/issues` — история и создание выдачи количества со склада; `GET /stock/issues/{issue_id}` — отдельная запись.
- `PATCH /stock/issues/{issue_id}` — изменить выдачу или указать `returned_at`; `DELETE` — удалить запись.
- `GET /health` — проверка доступности приложения.

Пример тела запроса:

```json
{
  "inventory_number": "INV-0001",
  "device_type": "router",
  "manufacturer": "Example",
  "model": "XR-100",
  "serial_number": "SN-12345",
  "price": "12000.00",
  "status": "active",
  "location": "Офис, серверная",
  "responsible_person": "Иван Иванов",
  "ip_address": "192.168.1.1",
  "notes": "Основной маршрутизатор"
}
```

Цены задаются в одной выбранной для учета валюте (валюта не фиксируется приложением). Основной `/stock/balance` рассчитывает количество и стоимость из устройств в `devices`, у которых нет активной выдачи (`issued_to` пуст). Цена устройства без значения не входит в денежную сумму и отражается в `unpriced_count`. Выдача через `/devices/{device_id}/issue` снимает устройство с общего складского баланса, возврат через `/devices/{device_id}/return` возвращает его. Позиции поставок учитываются отдельно в `/stock/supplies/balance`: для поставки укажите `supplier`, `supplied_at` и массив `items`; выдача позиции уменьшает ее остаток, а заполнение `returned_at` возвращает количество. Удаление поставки, позиции или устройства с историей выдач запрещено, чтобы сохранить учетную историю.

Статусы устройств: `active`, `repair`, `storage`, `retired`. Поле `is_in_stock` показывает, выдано ли зарегистрированное устройство. Все пользователи Google имеют полный доступ к API; роли и разграничение доступа не реализованы.

## Тесты

```powershell
poetry install
poetry run pytest
```
