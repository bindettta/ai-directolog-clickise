"""Локальная диагностика строк отчёта Директа за один период."""
from collections import defaultdict
from decimal import Decimal
import re
from review import norm, related_query, rp_brand


def segment(product, term, brand="", category=""):
    text = norm(term)
    words = set(text.split())
    if not text:
        return "Запрос скрыт"
    if "конкурентов" in brand:
        return "Конкуренты"
    if "вашего бренда" in brand:
        return "Свой бренд"
    if rp_brand(product) and related_query(product, term):
        return "Свой бренд"
    if words & {"вакансии", "вакансия", "резюме", "реферат"} and not (
            words & set(norm(product).split()) & {"вакансии", "вакансия", "резюме", "реферат"}):
        return "Возможно нецелевой"
    if re.search(r"\b(как|почему|что такое|инструкция|отзывы)\b", text):
        return "Информационный"
    if category in {"Сопутствующие запросы", "Альтернативные запросы"}:
        return "Околоцелевой"
    if related_query(product, term) or category in {"Целевые запросы", "Узкие запросы"}:
        if words & {"купить", "заказать", "цена", "стоимость", "оформить", "заявку", "записаться"}:
            return "Коммерческий"
        return "Общий тематический"
    return "Уточнить связь"


def report(product, rows):
    anomalies, converted = set(), set()
    totals = defaultdict(lambda: [Decimal(0), 0, 0])
    for row in rows:
        campaign = row["№ Кампании"]
        if "Поисковый запрос" in row:
            query = row["Поисковый запрос"].strip()
            group = segment(product, query, row.get("Упоминания брендов в запросах", ""),
                            row.get("Категория запроса", ""))
            channel = "Поиск"
        else:
            channel, group, query = ("РСЯ" if "Тип площадки" in row else "Площадки"), row["Тип условия показа"], row["Название площадки"]
        key = campaign, channel, group, query
        stats = totals[key]
        values = []
        for i, metric in enumerate(("Расход, ₽", "Клики", "Конверсии")):
            value = Decimal(str(row[metric]).replace(",", "."))
            if not value.is_finite() or value < 0 or (i and value != int(value)):
                raise ValueError(metric)
            values.append(value)
            stats[i] += value if not i else int(value)
        if values[2] > values[1]:
            anomalies.add(key)
        if values[2] and channel == "Поиск":
            converted.add((campaign, norm(query)))
    result = []
    for key, (cost, clicks, goals) in totals.items():
        campaign, channel, group, query = key
        if key in anomalies:
            note = "Проверить повторные цели и атрибуцию"
        elif goals:
            note = "Сверить качество целей до изменения ставок"
        elif channel == "Поиск" and not norm(query):
            note = "Запрос скрыт. Проверить группу без добавления минус-фраз"
        elif channel == "Поиск" and (campaign, norm(query)) in converted:
            note = "Есть конверсии в другом сегменте. Сохранить до сверки"
        elif cost and channel in ("РСЯ", "Площадки"):
            note = "Проверить площадку и условие показа отдельно"
        elif cost and group == "Возможно нецелевой":
            note = "Кандидат в минус-фразы после проверки смысла и пересечений"
        elif cost:
            note = "Проверить расход без конверсий, срок атрибуции и релевантность"
        else:
            note = "Недостаточно данных"
        result.append((*key, cost, clicks, goals, round(cost / goals, 2) if goals else None, note))
    return sorted(result, key=lambda x: (x[6] != 0, -x[4]))
