"""Campaign histories in chronological order, without client identifiers."""
from decimal import Decimal
from fractions import Fraction
from html import escape
import re


def month_number(period):
    year, month = map(int, period.split("-"))
    return year * 12 + month


def diagnose(previous, current):
    spend0, clicks0, leads0 = previous
    spend1, clicks1, leads1 = current
    if not leads1:
        return (" Заявок нет. CPA не определён. Сначала сверить цели, звонки и CRM, "
                "проверить отправку формы и задержку учёта заявок.")
    if not leads0:
        return " В прошлом месяце заявок не было. Сравнить CPA нельзя."
    if spend1 * leads0 <= spend0 * leads1:
        return ""
    delta = spend1 / leads1 - spend0 / leads0
    intro = f" Рост CPA на {delta:.2f} ₽."
    if not clicks0 or not clicks1:
        return intro + " Для разбора нужны клики за оба месяца."
    # CPA = CPC * clicks per lead. Average the two possible substitution orders.
    cpc0, cpc1 = Fraction(spend0) / clicks0, Fraction(spend1) / clicks1
    per_lead0, per_lead1 = Fraction(clicks0, leads0), Fraction(clicks1, leads1)
    price = (cpc1 - cpc0) * (per_lead0 + per_lead1) / 2
    conversion = (per_lead1 - per_lead0) * (cpc0 + cpc1) / 2
    effect = Decimal(price.numerator) / price.denominator
    intro += (f" Вклад цены клика {effect:+.2f} ₽, "
              f"конверсии {delta - effect:+.2f} ₽.")
    if min(leads0, leads1) < 3:
        return intro + " Мало заявок для устойчивого вывода. Проверить учёт обращений."
    if price > conversion:
        return intro + (" Сначала сравнить цену клика и долю трафика по запросам, "
                        "площадкам и устройствам. Сверить историю изменений стратегии.")
    if conversion > price:
        return intro + (" Сначала сверить цели и обращения с CRM, проверить форму и звонки. "
                        "Затем сравнить конверсию по устройствам и источникам.")
    return intro + " Вклад одинаковый. Сверить учёт заявок и цену клика по сегментам."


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
        clicks, leads = (None if clicks in ("-", "—", "") else int(clicks)), int(leads)
        if not 0 <= leads <= 10**12 or (clicks is not None and not leads <= clicks <= 10**12) or not cost:
            raise ValueError
        history = histories.setdefault(name, {})
        if month in history:
            raise ValueError
        history[month] = (cost, clicks, leads)
        totals[month] = totals.get(month, 0) + cost
    result = []
    latest = max(totals, default=None)
    for name, history in histories.items():
        periods = sorted(history)
        month = periods[-1]
        gap = len(periods) > 1 and month_number(month) - month_number(periods[-2]) > 1
        cost, clicks, leads = history[month]
        cpa = f"{cost/leads:.2f} ₽" if leads else "нет заявок"
        if not leads or leads < 3:
            action = "Мало заявок. Не увеличивать расход. Проверить звонки, цели, запросы и площадки. Согласовать предел следующего теста."
        elif cost <= target * leads:
            action = "Сохранить настройки. До масштабирования проверить качество, маржу и доступный бюджет."
        else:
            action = "Выше цели. Проверить дорогие сегменты и посадочную."
            if len(periods) > 1 and not gap:
                last, _, count = history[periods[-2]]
                if last > target * count:
                    action += " Два периода выше цели. Согласовать ограничение расходов и отдельный тест изменений."
        recent = [history[m] for m in periods[-2:]]
        total_leads = sum(v[2] for v in recent)
        weighted = sum(v[0] for v in recent) / total_leads if total_leads else None
        if leads <= 1 and cost >= 3 * target and (clicks is None or clicks >= 100):
            action = ("Предложить паузу этой кампании после сверки звонков и задержек. "
                      "Проверить концентрацию расхода по площадкам и запросам. Не расширять вывод на другие кампании.")
        if len(recent) == 2 and not gap:
            if all(s >= Decimal("1.5") * target * max(n, 1) for s, _, n in recent):
                action = "После сверки учёта заявок предложить паузу и разбор сегментов до нового теста."
            elif all(n >= 10 and s < target * n for s, _, n in recent) and totals[month] < budget:
                if cost * recent[0][2] > recent[0][0] * leads:
                    action = "CPA в пределах цели, но вырос. До проверки отложить увеличение бюджета."
                elif month != latest:
                    action = "Тогда показатели позволяли рассмотреть масштабирование."
                else:
                    action = ("Предложить поэтапное масштабирование после сверки полного бюджета и НДС. "
                              "Контролировать стоимость дополнительных заявок и остановить рост при превышении цели.")
            if weighted:
                action += f" Взвешенный CPA двух последних периодов {weighted:.2f} ₽."
            if all(c for _, c, _ in recent):
                action += " CPC " + " → ".join(f"{s/c:.2f}" for s,c,n in recent) + " ₽. "
                action += "Конверсия " + " → ".join(f"{n/c:.2%}" for s,c,n in recent) + "."
            action += diagnose(*recent)
        if cost > target * leads:
            needed = int((cost / target).to_integral_value(rounding="ROUND_CEILING"))
            action += f" При данном расходе для цели нужно минимум {needed} обращений."
        if totals[month] >= budget:
            action = ("Остановить дальнейшее наращивание расходов. Сверить общий бюджет, "
                      "списания, НДС и историю изменений. Причина отклонения требует проверки. " + action)
        if gap:
            action = (f"Между {periods[-2]} и {month} пропущены данные. "
                      "Вывод только за последний месяц. " + action)
        if month != latest:
            action = (f"За {latest} нет данных по этой кампании. До сверки не менять бюджет. "
                      f"Оценка на конец {month} по историческим данным: " + action)
        shown = clicks if clicks is not None else "нет данных"
        trend = " → ".join(f"{m} {v/n:.2f} ₽" if n else f"{m} без заявок"
                           for m in periods for v, _, n in [history[m]])
        result.append(f"{name} · {month}. Расход {cost:.2f} ₽, клики {shown}, заявки {leads}, CPA {cpa}. "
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
            '<p>Вклад факторов рассчитан как среднее двух порядков подстановки цены клика и конверсии. Причины изменений нужно проверить. Рекомендации по учебным порогам требуют согласования. Расчёты предварительные. Сверьте НДС, полноту бюджета, квалификацию и задержку заявок. '
            'Сравните CPA и число целевых обращений за следующий сопоставимый период. Кампании не изменялись.</p></main>').encode(), 200


FORM = """<hr><h2>Сравнить кампании по месяцам</h2>
<p>Учебный пример. Для своих расчётов замените строки целиком. Используйте условные обозначения.</p>
<form action="/monthly" method="post" target="_blank">
<label>Целевой CPA, ₽<input type="number" min="1" name="target" value="5000" required></label>
<label>Месячный лимит проекта, ₽<input type="number" min="1" name="limit" value="150000" required></label>
<label>Кампания | Год-месяц | Расход в ₽ | Клики (прочерк, если неизвестны) | Целевые обращения
<textarea rows="7" name="rows" required>A | 2026-01 | 30000 | 900 | 4
A | 2026-02 | 81000 | 2700 | 27
A | 2026-03 | 84000 | 2100 | 28
B | 2026-04 | 18000 | 750 | 1
C | 2026-05 | 70000 | 2000 | 7
C | 2026-06 | 60000 | 800 | 5</textarea></label>
<button>Сравнить три кампании</button></form>"""
