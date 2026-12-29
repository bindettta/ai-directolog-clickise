"""Local campaign structure for review. No API calls."""

PREFIXES = {"Поиск": "poisk", "РСЯ": "rsya", "Мастер кампаний": "mk", "Товарная": "tovar"}


def tracking_params(channel):
    return "utm_source=yandex_direct&utm_medium=cpc&utm_campaign=" + PREFIXES[channel] + "_{campaign_id}&utm_content={ad_id}&utm_term={keyword}"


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
            ads = [{k: ad[k] for k in ("Заголовок", "Текст")}
                   for ad in draft["Варианты объявлений"]
                   if ad["Сегмент"] == name and set(ad["Запросы"]) == set(terms)]
            if not ads or not terms:
                issues.append(f"Проверить фразы и объявления группы «{name}».")
            extensions = draft.get("Расширения для всех вариантов · на проверку", {})
            groups.append({"Название":name, "Фразы":terms, "Варианты":ads,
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
    if draft.get("Выбранное объявление"):
        issues.append("Отдельно свяжите выбранное объявление модели с группой.")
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
