"""Локальная подготовка материалов без доступа к кабинетам."""
import re
import semantics
from review import plan, unique, norm
from urllib.parse import urlsplit


def validate(brief):
    errors = []
    try:
        url = urlsplit(brief.website)
        if (url.scheme not in ("http", "https") or not url.hostname
                or "." not in url.hostname.strip(".") or url.username is not None
                or url.port == 0 or re.search(r"\s", brief.website)):
            raise ValueError
    except ValueError:
        errors.append("Укажите полный адрес сайта с https:// или http://.")
    amount = re.sub(r"[ \u00a0\u202f]", "", brief.budget.lower())
    if not re.fullmatch(r"[1-9]\d{0,11}(₽|руб\.?|р\.?)?", amount):
        errors.append("Укажите положительный бюджет в целых рублях за неделю.")
    return errors


def seed_terms(product, geo):
    """Поисковые гипотезы без предположений об ассортименте и наличии."""
    base, city = (" ".join(x.split()) for x in (product, geo))
    key = norm(base)
    terms = [base]
    if norm(city) and f" {norm(city)} " not in f" {key} ":
        terms.append(f"{base} {city}")
    if detect_intent(base) != "Общий спрос":
        return terms
    terms.append(f"{base} цены")
    if key == "стоматология":
        terms.extend(["запись к стоматологу", "записаться к стоматологу"])
    elif re.fullmatch(r"ремонт(?: .+)?", key):
        terms.append(f"заказать {base}")
    elif base.casefold().startswith("химчистка "):
        terms.append("заказать химчистку " + base.split(" ", 1)[1])
    elif key == "доставка цветов":
        terms.append("заказать цветы с доставкой")
    return terms


def build(brief, phrases="", benefit="", exclusions=""):
    def lines(raw):
        return list(dict.fromkeys(x.strip() for x in raw.splitlines() if x.strip()))

    product, geo = brief.niche, brief.geography
    terms = [t.strip() for t in phrases.splitlines() if t.strip()] or seed_terms(product, geo)
    negatives = lines(exclusions)
    eligible, rows = semantics.analyze(product, terms, negatives, detect_intent)
    conflicts = [n for n in negatives if any(n in r["Пересечения"] for r in rows)]
    groups = group_terms(unique(terms))
    campaign = plan(product, geo, eligible, negatives, benefit)
    quality = semantics.audit(rows, campaign)
    quality["Маски для проверки в Wordstat"] = seed_terms(product, geo)
    return {
        "Режим": "Черновик без отправки в Директ",
        "Продукт": product, "Регион": geo, "Сайт": brief.website,
        "Цель": brief.goal, "Целевой лид": brief.lead_definition,
        "Недельный лимит на все каналы": brief.budget,
        "Источник фраз": "Ввод пользователя" if lines(phrases) else "Гипотезы без данных Wordstat",
        "Поиск": groups, "Минус-фразы на проверку": negatives,
        "Пересечения по точным словам": conflicts,
        "РСЯ": {"Гипотеза аудитории": f"Интерес к теме «{product}» в регионе {geo}",
                "Задание дизайнеру": f"Показать продукт «{product}». Использовать согласованные материалы бренда."},
        "Преимущество для сверки": benefit,
        **campaign,
        "Контроль семантики": quality,
        "Поиск · отобранные фразы": group_terms(r["Фраза"] for r in rows if r["Статус"] == "В плане"),
        "До запуска": (["Разобрать пересечения с минус-фразами"] if conflicts else [])
            + ["Проверить спрос, тексты и посадочную", "Проверить цель Метрики и передачу лида в CRM",
               "Согласовать креативы, стратегию, расписание, распределение бюджета и запуск"],
    }


def diagnose(spend, cpa, leads, mature, approved, *, stable=False, verified=False, clicks=None, manual=False):
    if spend < 0 or cpa <= 0 or leads < 0:
        raise ValueError("Проверьте расход, целевой CPA и число лидов.")
    if clicks is not None and clicks < 0:
        raise ValueError("Проверьте клики.")
    if leads:
        summary = f"Фактический CPA по введённым лидам {spend / leads:.2f} ₽. "
        if not spend or (clicks is not None and leads > clicks):
            return summary + "Сверить расходы, повторные цели и атрибуцию."
        if not (mature and verified and stable):
            return summary + "Сохранить настройки. Проверить качество лидов, срок квалификации и устойчивость результата."
        if leads == 1 and spend != cpa:
            return summary + "Одна заявка. Сверить качество и собрать больше данных в пределах лимита. Бюджет и ставки пока не менять."
        if spend == cpa * leads:
            return summary + "Цель достигнута. Сохранить настройки."
        if spend < cpa * leads:
            return summary + "Согласовать отдельный тест роста бюджета после проверки маржи и загрузки отдела продаж."
        if manual and clicks:
            return summary + (f"Рассмотреть снижение ставки. При прежней конверсии средняя цена клика "
                              f"для цели {cpa * leads / clicks:.2f} ₽ вместо {spend / clicks:.2f} ₽. "
                              "Это расчёт средней цены, не размер ставки.")
        return summary + "Выше цели. Проверить дорогие сегменты и стратегию до изменения ставок."
    if spend >= 5 * cpa:
        return ("Рекомендована остановка только этого теста по согласованному лимиту 5 CPA."
                if approved else "Достигнуты 5 CPA. Запросить решение по тесту, бюджет не увеличивать.")
    if not mature:
        return "Дождаться квалификации лидов в пределах лимита. Проверить отслеживание."
    if spend >= 3 * cpa:
        return "Достигнуты 3 CPA без лидов. Проверить сайт, формы, телефоны, Метрику, CRM, запросы и площадки."
    return "Оснований для остановки по расходу недостаточно. Проверить качество трафика."


def detect_intent(term):
    text = norm(term)
    if re.search(r"\b(?:цен(?:а|ы|у|е|ой)|стоимость|стоимости|сколько сто(?:ит|ят)|прайс)\b", text):
        return "Стоимость"
    if re.search(r"\b(?:записаться|запись (?:к|на)|онлайн запись)\b", text):
        return "Запись"
    if re.search(r"\b(?:купить|заказать|покупка|оформить заказ)\b", text):
        return "Заказ"
    return "Общий спрос"


def group_terms(terms):
    groups = {}
    for term in terms:
        groups.setdefault(detect_intent(term), []).append(term)
    return groups
