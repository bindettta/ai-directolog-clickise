"""Разбор поисковых гипотез. Статистика РСЯ сюда не подмешивается."""
import re
import negative_checks as checks
from review import norm
from demand import segment
from urgency import classify

FLAGS = ("своими руками", "как сделать", "скачать", "вакансия", "вакансии",
         "резюме", "реферат", "бесплатно", "инструкция", "что такое")


def readiness(text):
    """Гипотеза для проверки по выдаче, без автоматического изменения ставок."""
    if re.search(r"\b(как выбрать|сравнить|сравнение|отзывы|какой выбрать)\b", text):
        return "Тёплый"
    if re.search(r"\b(как избавиться|как убрать|как устранить|принцип работы|что такое)\b", text):
        return "Холодный"
    if re.search(r"\b(купить|заказать|цена|стоимость|записаться)\b", text):
        return "Горячий"
    return "Проверить выдачу в регионе"


def analyze(product, terms, negatives, intent):
    seen, groups, rows = {}, {}, []
    orders = {}
    masks = checks.masks(negatives)
    generic = {"ремонт", "доставка", "продажа", "установка", "услуги", "аренда", "монтаж"}
    subject = set(norm(product).split()) - generic
    for term in terms:
        text = norm(term)
        words = set(text.split())
        key = tuple(sorted(text.split()))
        label = intent(term)
        hits = checks.intersections(term, masks)
        flag = next((f for f in FLAGS if f" {f} " in f" {text} "
                     and f" {f} " not in f" {norm(product)} "), "")
        game_download = flag == "скачать" and bool(
            set(norm(product).split()) & {"rp", "рп", "игра", "игры", "лаунчер"})
        status, reason = "Кандидат", "Проверить связь с услугой и объявлением"
        if not text:
            status, reason = "Проверить", "Нет слов"
        elif re.search(r'[!+"\[\]|()\-]', term):
            status, reason = "Проверить", "Возможные операторы или дефис. Сохранена исходная запись."
        elif hits:
            status = "Проверить" if any(re.search(r'[!+"\[\]|()]', n) for n in hits) else "Конфликт"
            reason = "Сверить минус-фразы и операторы вручную" if status == "Проверить" else "Пересечение с минус-фразами"
        elif game_download:
            status, reason = "Проверить", "Скачивание может быть целью. Сверить продукт и посадочную страницу."
        elif flag:
            status, reason = "Проверить", "Возможный нецелевой запрос"
        elif (subject and words & generic & set(norm(product).split()) and not words & subject
              and not (norm(product) == "доставка цветов" and "цветы" in words)):
            status, reason = "Проверить", "Совпадает только общий вид услуги"
        elif text in seen:
            status, reason = "Повтор", seen[text]
        else:
            seen[text] = term
            if key in orders:
                reason = "Сверить порядок слов с фразой «" + orders[key] + "»"
                status = "Проверить"
            else:
                orders[key] = term
                groups.setdefault(label, []).append(term)
        rows.append({"Фраза": term, "Группа": label, "Статус": status, "Причина": reason,
                     "Готовность к покупке": readiness(text),
                     "Тип спроса": segment(product, term),
                     "Срочность по тексту": classify(term)[0], "Пересечения": hits,
                     "Кандидат в минус-фразы": "" if game_download else flag})
    return groups, rows


def audit(rows, plan):
    active = {t: g["Сегмент"] for g in plan["Сегменты по намерению · гипотезы"] for t in g["Фразы"]}
    advertised = {(t, a["Сегмент"]) for a in plan["Варианты объявлений"] for t in a["Запросы"]}
    errors = []
    for row in rows:
        term = row["Фраза"]
        if row["Статус"] != "Кандидат":
            continue
        if term not in active:
            row.update(Статус="Проверить", Причина="Не прошла проверка связи с продуктом или брифа")
        elif (term, row["Группа"]) not in advertised:
            row.update(Статус="Проверить", Причина="Нет объявления для группы")
        else:
            row.update(Статус="В плане", Причина="Есть группа и объявление. Требуется проверка спроса.")
    accepted = {r["Фраза"] for r in rows if r["Статус"] == "В плане"}
    if not accepted:
        errors.append("Нет поисковых фраз с объявлениями.")
    if set(active) != accepted or {t for t, _ in advertised} != accepted:
        errors.append("Сверить состав групп и объявлений.")
    counts = {k: sum(r["Статус"] == k for r in rows)
              for k in ("В плане", "Проверить", "Конфликт", "Повтор")}
    return {"Всего": len(rows), **counts, "Ошибки": errors, "Разбор": rows,
            "Пересечения групп": checks.group_overlaps(active),
            "Кандидаты в минус-фразы для проверки": sorted({r["Кандидат в минус-фразы"] for r in rows} - {""})}
