# Интеграции

## Wordstat API

- Endpoint: `https://searchapi.api.cloud.yandex.net/v2/wordstat/topRequests`
- Метод: `POST`
- Авторизация: `Authorization: Api-Key ${YANDEX_WORDSTAT_API_KEY}`
- Параметры: фраза, каталог Yandex Cloud, количество результатов.
- Используется для частотности, похожих запросов и расширения семантики.

## Яндекс Директ API v5

- Base URL: `https://api.direct.yandex.com/json/v5/`
- Метод: `POST`
- Авторизация: `Authorization: Bearer ${YANDEX_DIRECT_TOKEN}`
- Кабинет передаётся заголовком `Client-Login`.
- Все операции записи требуют отдельного подтверждения пользователя.

## Яндекс Метрика API

Подключать только после определения нужных отчётов и целей. Токен хранить в окружении, не в исходниках.

## Переменные окружения

См. `.env.example`. Фактические значения в репозиторий не добавлять.
# Интеграции

## Первый read-only срез

Клиенты в `integrations/yandex_direct/` и `integrations/wordstat/` дают
минимальный доступ только на чтение:

- Яндекс Директ: список кампаний через OAuth-токен и `Client-Login`;
- Wordstat: популярные запросы через существующий маршрут Yandex Cloud Search
  API (`Api-Key` и `folderId`).

Токены и ключи передаются в конструкторы из окружения или защищённого хранилища.
В репозиторий они не записываются. Методы изменения кампаний намеренно не
реализованы до отдельного этапа практики и явного разрешения.

## Общий сборщик для скилла

`integrations/collector.py` — единая read-only граница между API и скиллом.
`ReadOnlyCollector.collect()` возвращает кампании Директа и, если передана
фраза, данные Wordstat в одном словаре. Сборщик можно создать из окружения
через `ReadOnlyCollector.from_environment()`.

Рекомендуемый запуск через защищённые файлы секретов:

```bash
export YANDEX_DIRECT_OAUTH_TOKEN_FILE=/home/agent/.secrets/yandex-direct-token
export YANDEX_DIRECT_CLIENT_LOGIN=your-client-login
export YANDEX_WORDSTAT_API_KEY_FILE=/home/agent/.secrets/yandex-wordstat-key
export YANDEX_WORDSTAT_FOLDER_ID_FILE=/home/agent/.secrets/yandex-wordstat-folder-id
```

Значения секретов не выводить в логи и не передавать в модель.

Локальная проверка:

```bash
python3 -m unittest -v
```
