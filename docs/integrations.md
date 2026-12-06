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
