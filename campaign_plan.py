"""Local campaign structure for review. No API calls."""

PREFIXES = {"Поиск": "poisk", "РСЯ": "rsya", "Мастер кампаний": "mk", "Товарная": "tovar"}


def tracking_params(channel):
    return "utm_source=yandex_direct&utm_medium=cpc&utm_campaign=" + PREFIXES[channel] + "_{campaign_id}&utm_content={ad_id}&utm_term={keyword}"


def normalize_query(text):
    return " ".join(text.casefold().split())


def assemble(draft):
    settings = draft["Настройки для согласования"]
    budgets = settings["Бюджет на неделю, ₽"]
    cards = []
    issues = []
    if budgets.get("Не распределено"):
        issues.append("Сначала распределите недельный бюджет между каналами.")
    if budgets.get("Поиск"):
        groups = []
        for source in draft["Сегменты по намерению · гипотезы"]:
            name = source["Сегмент"]
            terms = source["Фразы"]
            ads = [{k: ad[k] for k in ("Заголовок", "Текст", "Дополнительный заголовок") if ad.get(k)}
                   for ad in draft["Варианты объявлений"]
                   if ad["Сегмент"] == name and set(ad["Запросы"]) == set(terms)]
            if not ads or not terms:
                issues.append(f"Проверить фразы и объявления группы «{name}».")
            extensions = draft.get("Расширения для всех вариантов · на проверку", {})
            groups.append({"Название":name, "Фразы":terms, "Варианты":ads,
                           "Путь": extensions.get("Отображаемый путь","").split(" · ")[0],
                           "Быстрые ссылки": extensions.get("Быстрые ссылки", []),
                           "Уточнения": extensions.get("Уточнения", []),
                           "Параметры URL": tracking_params("Поиск"),
                           "Корректировки": settings.get("Корректировки", "Проверить")})
        if not groups:
            issues.append("Для Поиска нет групп с проверенными фразами.")
        cards.append({"Канал":"Поиск", "На неделю":budgets["Поиск"], "Группы":groups})
    if budgets.get("РСЯ"):
        cards.append({"Канал":"РСЯ", "На неделю":budgets["РСЯ"],
                      "Корректировки": settings.get("Корректировки", "Проверить"),
                      "Стратегия": "Максимум конверсий", "Оплата": "За клики",
                      "Параметры URL": tracking_params("РСЯ"),
                      "Группы РСЯ": draft["РСЯ"].get("Группы РСЯ", []),
                      "Аудитория":draft["РСЯ"], "Задания":draft["ТЗ на креативы"]})
        issues.append("Для РСЯ подтвердите аудиторию и приложите готовые креативы.")
    selected = draft.get("Выбранное объявление")
    if selected:
        query = normalize_query(selected.get("Запрос", ""))
        matches = [group for card in cards for group in card.get("Группы", [])
                   if query and any(normalize_query(term) == query for term in group["Фразы"])]
        if len(matches) == 1:
            matches[0]["Выбранное объявление ИИ на проверку"] = {
                key: selected[key] for key in ("Запрос", "Заголовок", "Текст")}
            issues.append(f'Проверьте выбранное объявление для всех фраз группы «{matches[0]["Название"]}».')
        elif matches:
            issues.append("Запрос встречается в нескольких группах Поиска. Выберите группу вручную.")
        else:
            issues.append("У выбранного объявления нет точного совпадения с фразой Поиска. Проверьте запрос.")
    return {"Кампании": cards, "Проверить":issues, "Отправлено":False}


def search_strategy(weekly, inputs):
    if not weekly:
        return "Нет бюджета Поиска"
    clicks = "Максимум кликов с оплатой за клики"
    raw = inputs.get("cpa", "").replace(" ", "").replace(",", ".")
    try:
        price = float(raw)
        if not 0.01 <= price <= 1e12:
            raise ValueError
    except ValueError:
        return clicks + ". Уточнить цену конверсии в рублях."
    forecast = weekly / price
    reason = f"Прогноз за неделю {weekly} ₽ / {price:g} ₽ ≈ {forecast:.2f} заявки."
    verified = all(inputs.get(k, "").isdigit() and inputs[k].strip("0")
                   for k in ("counter", "objective"))
    if forecast < 10:
        return f"{clicks}. {reason} Меньше рабочего ориентира в 10 заявок."
    if not verified or inputs.get("confirmed", "").strip().lower() != "да":
        return f"{clicks}. {reason} Подтвердить цель и статистику."
    return f"Максимум конверсий. {reason} Цель и статистика подтверждены пользователем."


def network_review(card, website, region):
    """Build a review packet without treating audience hints as keyword targets."""
    from urllib.parse import urlsplit, parse_qsl
    import re
    url = urlsplit(website)
    if not url.hostname or url.scheme not in ("http", "https") or url.username is not None:
        raise ValueError("Проверьте адрес посадочной РСЯ.")
    if any(k.lower().startswith("utm_") for k, _ in parse_qsl(url.query, keep_blank_values=True)):
        raise ValueError("Согласуйте существующие UTM-метки РСЯ.")
    if not re.fullmatch(r"[1-9][0-9]{0,9}", region):
        raise ValueError("Сверьте ID региона для РСЯ.")
    link = url._replace(query="&".join(filter(None, (url.query, card["Параметры URL"])))).geturl()
    briefs = {item["Сегмент"]: item for item in card["Задания"]}
    packets = []
    for group in card["Группы РСЯ"]:
        name = group["Название"]
        unique = {}
        for term in group["Условия"]:
            key = normalize_query(term)
            if key:
                unique.setdefault(key, term.strip())
        if not unique:
            continue
        packets.append({"Название": name, "Регион": int(region), "Ссылка": link,
                        "Условия": list(unique.values()), "Задание": briefs[name],
                        "Проверка": {"Интересы": "Подберите ID интересов в справочнике.",
                                     "Сайты конкурентов": "Подтвердите сегмент похожей аудитории.",
                                     "Широкие ключи": "Проверьте охват тематических фраз."}[name]})
    if not packets:
        raise ValueError("Добавьте хотя бы одно условие показа РСЯ.")
    return packets
