"""Campaign histories in chronological order, without client identifiers."""
from decimal import Decimal
from html import escape
import re


def analyze(rows, target, budget):
    if not 0 < target <= 10**12 or not 0 < budget <= 10**12:
        raise ValueError
    histories = {}
    totals = {}
    for line in rows.strip().splitlines():
        name, month, raw, clicks, leads = map(str.strip, line.split("|"))
        if not name or not re.fullmatch(r"[0-9]{4}-(0[1-9]|1[012])", month):
            raise ValueError
        if not re.fullmatch(r"[0-9]{1,12}([,.][0-9]{1,2})?", raw):
            raise ValueError
        cost = Decimal(raw.replace(",", "."))
        clicks, leads = int(clicks), int(leads)
        if not 0 <= leads <= clicks <= 10**12 or not cost:
            raise ValueError
        history = histories.setdefault(name, {})
        if month in history:
            raise ValueError
        history[month] = (cost, clicks, leads)
        totals[month] = totals.get(month, 0) + cost
    result = []
    for name, history in histories.items():
        periods = sorted(history)
        month = periods[-1]
        cost, clicks, leads = history[month]
        cpa = f"{cost/leads:.2f} ₽" if leads else "нет заявок"
        if not leads or leads < 3:
            action = "Мало заявок. Не увеличивать расход. Проверить звонки, цели, запросы и площадки. Согласовать предел следующего теста."
        elif cost <= target * leads:
            action = "Сохранить настройки. До масштабирования проверить качество, маржу и доступный бюджет."
        else:
            action = "Выше цели. Проверить дорогие сегменты и посадочную."
            if len(periods) > 1:
                last, _, count = history[periods[-2]]
                if last > target * count:
                    action += " Два периода выше цели. Согласовать ограничение расходов и отдельный тест изменений."
        recent = [history[m] for m in periods[-2:]]
        total_leads = sum(v[2] for v in recent)
        weighted = sum(v[0] for v in recent) / total_leads if total_leads else None
        if leads <= 1 and cost >= 3 * target and clicks >= 100:
            action = ("Предложить паузу этой кампании после сверки звонков и задержек. "
                      "Проверить концентрацию расхода по площадкам и запросам. Не расширять вывод на другие кампании.")
        if len(recent) == 2:
            if all(s >= Decimal("1.5") * target * max(n, 1) for s, _, n in recent):
                action = "Предложить паузу и проверить источники дорогих кликов по запросам и площадкам до нового теста."
            elif all(n >= 10 and s < target * n for s, _, n in recent) and totals[month] < budget:
                action = ("Предложить поэтапное масштабирование после сверки полного бюджета и НДС. "
                          "Контролировать стоимость дополнительных заявок и остановить рост при превышении цели.")
            if weighted:
                action += f" Взвешенный CPA двух последних периодов {weighted:.2f} ₽."
            if all(c for _, c, _ in recent):
                action += " CPC " + " → ".join(f"{s/c:.2f}" for s,c,n in recent) + " ₽. "
                action += "Конверсия " + " → ".join(f"{n/c:.2%}" for s,c,n in recent) + "."
        trend = " → ".join(f"{m} {v/n:.2f} ₽" if n else f"{m} без заявок"
                           for m in periods for v, _, n in [history[m]])
        result.append(f"{name} · {month}. Расход {cost:.2f} ₽, клики {clicks}, заявки {leads}, CPA {cpa}. "
                      f"Динамика CPA {trend}. {action} Сумма по введённым кампаниям за месяц {totals[month]:.2f} ₽ "
                      f"при лимите проекта {budget} ₽." + (" Лимит превышен." if totals[month] > budget else ""))
    if not result:
        raise ValueError
    return result


def page(values):
    try:
        lines = analyze(values["rows"], int(values["target"]), int(values["limit"]))
    except (ValueError, KeyError):
        return '<meta charset="utf-8">Проверьте пять полей в строке, числа и повторы кампании за месяц.'.encode(), 400
    return ('<meta charset="utf-8"><main style="max-width:760px;margin:auto;font:18px/1.6 system-ui">'
            '<h1>Проверка по месяцам</h1>' + "".join("<p>"+escape(x)+"</p>" for x in lines) +
            '<p>Рекомендации по учебным порогам требуют согласования. Расчёты предварительные. Сверьте НДС, полноту бюджета, квалификацию и задержку заявок. '
            'Сравните CPA и число целевых обращений за следующий сопоставимый период. Кампании не изменялись.</p></main>').encode(), 200


FORM = """<hr><h2>Сравнить кампании по месяцам</h2>
<p>Учебный пример. Для своих расчётов замените строки целиком. Используйте условные обозначения.</p>
<form action="/monthly" method="post" target="_blank">
<label>Целевой CPA, ₽<input type="number" min="1" name="target" value="5000" required></label>
<label>Месячный лимит проекта, ₽<input type="number" min="1" name="limit" value="150000" required></label>
<label>Кампания | Год-месяц | Расход в ₽ | Клики | Целевые обращения
<textarea rows="7" name="rows" required>A | 2026-01 | 30000 | 900 | 4
A | 2026-02 | 81000 | 2700 | 27
A | 2026-03 | 84000 | 2100 | 28
B | 2026-04 | 18000 | 750 | 1
C | 2026-05 | 70000 | 2000 | 7
C | 2026-06 | 60000 | 800 | 5</textarea></label>
<button>Сравнить три кампании</button></form>"""
