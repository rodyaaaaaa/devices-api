# Учет терминалов и маршрутизаторов

API-проект на FastAPI с асинхронным SQLAlchemy и PostgreSQL. Код разделен на bounded contexts `auth`, `inventory`, `installations` и `support`; внутри контекстов выделены доменный, прикладной, инфраструктурный и HTTP-слои. Общая инфраструктура находится в `app/contexts/shared`.

## Возможности

- Добавление, просмотр, изменение и удаление устройств.
- Типы устройств: `terminal` и `router`.
- Учет инвентарного и серийного номеров, производителя, модели, цены, статуса, местоположения, ответственного, IP-адреса и примечаний.
- Фильтрация списка по типу и статусу.
- Проверка уникальности инвентарного и серийного номеров.
- Учет поставок и их позиций с количеством и ценой за единицу.
- Регистрация физических устройств в позициях поставки, складской остаток и история статусов.
- Выдача со склада и возврат с восстановлением предыдущего статуса устройства.
- Установка устройства у заказчика только при наличии устройства на складе.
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
- `GET /devices/{device_id}/status-history` — история изменений статуса.
- `POST /devices/{device_id}/installations` — установить устройство у заказчика; устройство должно быть доступно на складе.
- `GET /devices/{device_id}/installations`, `GET /installations/` — история установок.
- `GET /supplies` — список поставок.
- `POST /supplies` — создать поставку с позициями.
- `POST /supplies/{supply_id}/devices` — зарегистрировать единицу оборудования в позиции поставки. Передайте `supply_item_id` и либо `device_id` существующего устройства, либо вложенный объект `device` для нового.
- `GET /supplies/{supply_id}`, `PATCH /supplies/{supply_id}`, `DELETE /supplies/{supply_id}` — получить, изменить или удалить поставку.
- `POST /supplies/{supply_id}/items` — добавить позицию; `GET`/`PATCH`/`DELETE /supply-items/{item_id}` — получить, изменить или удалить ее.
- `GET /stock/balance` — количество доступных устройств и сумма их цен, с разбивкой по типу.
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

Цены задаются в одной выбранной для учета валюте (валюта не фиксируется приложением). `/stock/balance` считает только устройства со статусом `active` или `storage`, которые не выданы. Цена устройства без значения не входит в денежную сумму и отражается в `unpriced_count`. Выдача через `/devices/{device_id}/issue` снимает устройство с баланса, возврат через `/devices/{device_id}/return` восстанавливает его прежний складской статус. Позиции поставок учитываются отдельно в `/stock/supplies/balance`: для поставки укажите `supplier`, `supplied_at` и массив `items`; выдача незарегистрированного количества уменьшает остаток, а заполнение `returned_at` возвращает количество. Удаление поставки, позиции или устройства, связанных с историей выдач, установок или зарегистрированными устройствами, запрещено.

Статусы устройств: `active`, `storage`, `issued`, `installed`, `repair`, `retired`. Выдача, возврат, приемка и установка автоматически записываются в историю статусов. Ручное изменение статуса через `PATCH /devices/{device_id}` не может обойти процессы выдачи и установки. `is_in_stock` учитывает статус и текущую выдачу.

Позиция поставки хранит общее количество модели. Регистрация физического устройства связывает его с позицией, но не создает вторую складскую единицу: баланс позиции показывает еще не зарегистрированные устройства, а зарегистрированные устройства учитываются отдельно. Нельзя зарегистрировать больше устройств, чем принято по позиции. Установка переводит устройство в статус `installed` и исключает его из складских остатков.

Контекст `support` создан как DDD-заготовка с отдельными слоями. Модель обращений, правила и API не добавлялись, поскольку бизнес-процесс техподдержки еще не определен.

Файлы старых модулей верхнего уровня (`app.models`, `app.schemas`, `app.repository`, `app.service`, `app.router`, `app.auth`, `app.database`) сохранены как совместимые экспорты; новая реализация находится в `app/contexts`.

## Тесты

```powershell
poetry install
poetry run pytest
```
