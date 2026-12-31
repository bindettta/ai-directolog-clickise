"""Draft-only pricing and explicit checks before making test recommendations."""
from ad_fields import decorate, valid

RISKS = {
    "holiday": ("Праздники или сезонность", "сопоставьте одинаковые дни недели и сезон прошлого года"),
    "lag": ("Конверсии ещё поступают", "дождитесь закрытия окна атрибуции"),
    "demand": ("Изменился спрос", "сравните спрос в регионе и показы по тем же запросам"),
    "site": ("Сбой сайта или телефонии", "проведите тестовую заявку и звонок до CRM"),
    "duplicates": ("Дубли целей", "сверьте уникальные сделки и повторные события Метрики"),
    "sales": ("Заявки не обработаны", "проверьте пропущенные звонки и скорость ответа"),
    "sample": ("Мало наблюдений", "соберите сопоставимые периоды в рамках лимита"),
    "mixed": ("Изменилось несколько факторов", "разделите изменения и проверьте по одному"),
}


def risk_note(values, note, spend, cpa, leads):
    checks = [tip for key, (_, tip) in RISKS.items() if "risk_"+key in values]
    if not checks:
        return note
    limit = note if not leads and spend >= 5*cpa else ""
    return ("Причина изменения не установлена. Ставки и бюджет не менять. " +
            "Проверьте данные — " + ", ".join(checks) + ". " + limit).strip()


def apply_price(draft, price):
    offer = f"Цена — {price} ₽."
    for group in draft["Сегменты по намерению · гипотезы"]:
        group["Предложение"] = offer + " " + group["Предложение"]
    for ad in draft["Варианты объявлений"]:
        text = offer + " " + ad["Текст"]
        ad["Текст"] = text if valid(text, 81, 23) else offer + " Уточните условия."
        decorate(ad, draft["Регион"])
