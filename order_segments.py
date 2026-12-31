"""One period and one non-overlapping segmentation per UTF-8 CSV."""
import csv
import re
from decimal import Decimal


def review(stream, target=None):
    if target is not None and not re.fullmatch(r"[1-9][0-9]{0,8}", str(target)):
        raise ValueError("Цель задайте в целых рублях")
    table = csv.reader(stream, delimiter=";")
    if next(table, []) != ["Сегмент", "Расход", "Заказы"]:
        raise ValueError("Нужна шапка Сегмент;Расход;Заказы")
    return rank(table, target)


def rank(table, target=None):
    ranked, missing, seen = [], [], set()
    for index, row in enumerate(table, 2):
        if len(row) != 3:
            raise ValueError(f"Проверьте строку {index}")
        name, raw, count = map(str.strip, row)
        if (not name or name.casefold() in seen or
                not re.fullmatch(r"[0-9]{1,12}([,.][0-9]{1,2})?", raw) or
                not re.fullmatch(r"[0-9]{0,9}", count)):
            raise ValueError(f"Проверьте сегмент и числа в строке {index}")
        seen.add(name.casefold())
        cost = Decimal(raw.replace(",", "."))
        prefix = f"{name} · расход {cost:.2f} ₽ · "
        if not count:
            missing.append(prefix + "нет данных CRM. Сверить выгрузку.")
            continue
        orders = int(count)
        if orders:
            detail = f"заказов {orders} · цена заказа {cost/orders:.2f} ₽"
        else:
            detail = "0 заказов · цена заказа не определена"
            if cost:
                detail += ". До роста бюджета проверить атрибуцию и задержку заказов"
        excess = max(Decimal(0), cost - int(target) * orders) if target else None
        if target:
            detail += f" · расход сверх цели {excess:.2f} ₽"
        ranked.append((excess if target else cost, prefix + detail))
    if not seen:
        raise ValueError("Нет сегментов")
    header = ("По убыванию разницы между расходом и целевой ценой, умноженной на число заказов. "
              "Это не прогноз экономии." if target else
              "По убыванию расхода. Без целевой цены заказа эффективность не оценена.")
    return [header] + [line for _, line in sorted(ranked, key=lambda x: -x[0])] + missing
