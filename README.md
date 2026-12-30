# API Gateway для SaaS-сервисов

## Назначение проекта

Единая HTTP-точка входа для клиентов SaaS и интерфейса мониторинга. Полезна разработчикам фронтенда и сервисов, которым нужен общий адрес для запросов.

## Функциональность

Проксирование HTTP-запросов по префиксу, проверка JWT для защищённых маршрутов, передача идентификатора пользователя, проксирование Grafana по HTTP и WebSocket, health check и сбор метрик.

## Архитектура

`main.py` использует асинхронный клиент HTTPX и карту адресов из `settings.py`. Запросы к Grafana идут по отдельным обработчикам. Prometheus собирает метрики шлюза, Grafana подключается как отдельный сервис. Постоянная БД приложения и брокер сообщений отсутствуют.

### С чего начать чтение кода

- [`main.py`](main.py)
- [`settings.py`](settings.py)
- [`prometheus.yml`](prometheus.yml)

[Граф связей Graphify](graphify-out/graph.html) · [Отчёт Graphify](graphify-out/GRAPH_REPORT.md)

Для поиска по графу из корня репозитория выполните `graphify god-nodes --top 5` или `graphify query "имя функции или модуля"`.

## Технологический стек

Python 3.11, FastAPI, Uvicorn, HTTPX, python-jose, websockets, Prometheus, Grafana, Docker Compose.

## Технические решения

Шлюз извлекает `sub` из JWT и передаёт его в `X-User-Id`. Переиспользуемый HTTP-клиент закрывается при остановке. Список открытых путей задаётся конфигурацией.

## Запуск проекта

Задайте `JWT_SECRET_KEY`, `SERVICES_URLS` и согласуйте `ALGORITHM` и `NO_CREDENTIALS_PATHS` с сервисами. Карта `SERVICES_URLS` задаётся JSON-объектом с адресами, доступными из контейнера. Создайте общую сеть `saas_network`, если её ещё нет. Затем выполните `docker compose up --build`. Шлюз доступен на порту 8000. Миграций нет.

## Примеры API

`GET /health`, `GET /metrics`, `/api/{path}` для GET, POST, PUT, DELETE, PATCH, `/api/grafana/{path}` и WebSocket `/api/grafana/api/live/ws`.

```bash
curl -i http://localhost:8000/health
```

## Тестирование

В исходниках проекта отдельный набор автоматических тестов не обнаружен. Для ручной проверки используйте сценарий из раздела «Примеры API» на тестовой инфраструктуре.

## Ограничения и дальнейшее развитие

Нужны контрактные проверки прокси, включая ошибки downstream, заголовки и открытые пути.

## Мой вклад

TODO — описать свою роль, реализованные компоненты и принятые технические решения.

[Технический обзор проекта](PROJECT_REVIEW.md)

## Gateway v4 • isolated target
Launch edge:app with uvicorn, TLS, --no-proxy-headers and --no-access-log. Environment is listed in .env.example. Install requirements-v4.txt. Use pytest test_edge.py test_keys.py. Replace the old entrypoint only at an approved cutover. No Grafana, arbitrary forwarding, support, machine grants, financial administration or webhooks at this edge. Hosted login and authorization belong directly to Identity.

Exact public paths are GET /health, /ready, /tariffs?product_id=…, /tariffs/{id} and POST /api/v2/identity/{register,email/verify,email/resend,password/reset-request,password/reset}. Authenticated paths are GET /api/v2/identity/me, POST /api/v2/orders, POST /api/v2/orders/{uuid}/payments and GET /api/v2/payments/{id}. Billing mutations require a stable Idempotency-Key. Retry only after inspecting the response. No browser cookies. Rate budget is per process and peer, use a single instance until a distributed ingress is approved. No CORS. See docs/openapi-v4.json for the proxy interface and upstream contracts for schemas.
