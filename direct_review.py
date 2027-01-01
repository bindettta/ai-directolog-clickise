"""Private, opt-in creation of a search draft."""
from integrations.yandex_direct.client import YandexDirectClient
from integrations.yandex_direct.draft_campaign import ENDPOINT
from integrations.yandex_direct.search_plan import populate
import os
import secrets
from datetime import date, timedelta
from html import escape
from integrations.config import secret
from integrations.yandex_direct.draft_campaign import create_empty
from projects import Project


def enabled(account):
    return account != "demo" and account == os.getenv("CLICKISE_EMPTY_DRAFT_LOGIN")


def form(store, draft):
    account, project = store.key
    if not enabled(account) or not any(c["Канал"] == "Поиск" for c in draft["Структура кампаний"]["Кампании"]):
        return ""
    version = draft["Перед запуском"]["Версия материалов"]
    name = "ТЕСТ CLICKISE — " + project
    start = (date.today() + timedelta(days=30)).isoformat()
    ticket = secrets.token_hex(16)
    groups = next(c.get("Пакет Поиска для проверки") for c in draft["Структура кампаний"]["Кампании"]
                  if c["Канал"] == "Поиск")
    extra = ""
    if groups and account == os.getenv("CLICKISE_SEARCH_DRAFT_LOGIN"):
        extra = f"""<fieldset><legend>Вместо пустого черновика</legend>
        <p>Групп {len(groups)}, фраз {sum(len(g["Keywords"]) for g in groups)},
        объявлений {sum(len(g["TextAds"]) for g in groups)}. С проверенными расширениями из пакета. Без кандидата ИИ,
        настройки бюджета, модерации и запуска. Сверьте регион, исключения и ссылки в JSON.</p>
        <button name="mode" value="search">Создать и заполнить черновик Поиска</button></fieldset>"""
    store.put("current", "empty_ticket", [ticket, name, start, version, groups])
    return f"""<form method="post" action="/empty">
    <h3>Отдельный тест записи в Директ</h3>
    <p>{escape(account)} · {escape(name)} · {start} · версия {escape(version)}</p>
    <p>Первая кнопка создаст пустой черновик Поиска без объявлений, бюджета, модерации и запуска.
    Содержимое плана не переносится. Повторное название будет пропущено.</p>
    <input type="hidden" name="account" value="{escape(account)}">
    <input type="hidden" name="project" value="{escape(project)}">
    <input type="hidden" name="ticket" value="{ticket}">
    <label>Для подтверждения введите название целиком<input name="confirm" required></label>
    <button>Создать пустой черновик</button>{extra}</form>"""


def submit(values):
    account = values["account"]
    if not enabled(account):
        raise ValueError
    store = Project(account, values["project"])
    approval = store.get("current", "empty_ticket")
    if not approval or len(approval) != 5:
        raise ValueError
    ticket, name, start, version, groups = approval
    mode = values.get("mode", "empty")
    if mode not in ("search", "empty") or (mode == "search" and
            (not groups or account != os.getenv("CLICKISE_SEARCH_DRAFT_LOGIN"))):
        raise ValueError
    if not ticket or values["ticket"] != ticket or values["confirm"] != name:
        raise ValueError
    state = store.get("current","control")
    if state and (state["version"] != version or state["status"] != "Согласовано"):
        raise ValueError("Передача остановлена")
    import review_gate
    review_gate.review(store.get("current", "brief") or {})
    store.claim("empty_ticket", approval)
    if store.get("current", "empty_pending"):
        return "Неизвестен результат предыдущей записи. Сначала сверьте кабинет вручную."
    store.put("current", "empty_pending", [name, start, version])
    result = create_empty(secret("YANDEX_DIRECT_OAUTH_TOKEN"), account, name, start,
                          confirmation=(account, name, start))
    if result.get("existing"):
        message = "Кампания с таким названием существует. Дубликат не создан."
    elif len(result.get("verified", [])) == 1 and result["verified"][0].get("Status") == "DRAFT" and result["verified"][0].get("State") == "OFF":
        message = f'Проверен черновик DRAFT/OFF №{int(result["created"]["Id"])}.'
        if mode == "search":
            api = YandexDirectClient(secret("YANDEX_DIRECT_OAUTH_TOKEN"), account, base_url=ENDPOINT)
            def record(service, pos, ids):
                store.put(version, f"transfer_{service}_{pos}", ids)
            store.put(version, "transfer_campaign", result["created"]["Id"])
            message += " " + populate(api, result["created"]["Id"], groups, record)
            from moderation import register
            register(store, version, result["created"]["Id"], name, groups, "transfer_Ads_")
    else:
        return "Не удалось подтвердить результат. Проверьте кабинет вручную."
    store.put(version, "empty_result", message)
    store.put("current", "empty_pending", None)
    return message
