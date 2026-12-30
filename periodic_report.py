"""Comparable aggregate reports, including unequal calendar months."""
from decimal import Decimal
from owner_insights import periods


def totals(rows, dates):
    views, clicks, cost = map(sum,zip(*rows.values()))
    days = (dates[1]-dates[0]).days+1
    return dict(дней=days, показы=views, клики=clicks, расход=str(cost),
                в_день=f'{cost/days:.2f}', кликов_в_день=f'{clicks/days:.2f}')


def bars(a,b):
    top = max(a,b)
    return ['▰'*round(10*x/top) if top and x else '·' for x in (a,b)]


def build(label,kind,today,fetch,ai=False):
    now, old = periods(kind,today)
    rows, prior = fetch(*now), fetch(*old)
    if rows is None or prior is None:
        raise RuntimeError
    heading = 'Месяц' if kind=='month' else 'Неделя'
    out = [f'📊 {label} · {heading} · {now[0]:%d.%m.%Y} — {now[1]:%d.%m.%Y}']
    if not rows:
        return out[0]+'\nНет данных за период. Проверьте кабинет и готовность отчёта.'
    cur = totals(rows,now)
    prev = totals(prior,old) if prior else None
    out.extend([f"Расход с НДС {Decimal(cur['расход']):.2f} ₽",f"Показы {cur['показы']} · клики {cur['клики']}"])
    if cur['клики']:
        out.append(f"Цена клика {Decimal(cur['расход'])/cur['клики']:.2f} ₽")
    if prev:
        out.append(f"Сравнение с {old[0]:%d.%m.%Y} — {old[1]:%d.%m.%Y}")
        for key,title in [('в_день','Расход в день, ₽'),('кликов_в_день','Кликов в день')]:
            a,b = Decimal(cur[key]),Decimal(prev[key])
            first,second = bars(a,b)
            change = f'{100*(a/b-1):+.1f}%' if b else 'нет базы для %'
            out.extend([f'{title} · {change}',f'Было {second} {b}',f'Стало {first} {a}'])
        if Decimal(cur['в_день']) > Decimal(prev['в_день']) and Decimal(cur['кликов_в_день']) <= Decimal(prev['кликов_в_день']):
            out.append('⚠️ Средний расход вырос без роста кликов. Проверьте цену клика и состав трафика.')
    else:
        out.append('Предыдущий период без данных. Сравнение недоступно.')
    top = max(rows,key=lambda cid:rows[cid][2])
    if rows[top][2]:
        out.append(f'Наибольший расход у кампании №{top} · {rows[top][2]:.2f} ₽.')
    out.append('План проверки\n1. Сверить заявки и продажи в CRM.\n2. Проверить запросы и площадки с наибольшим расходом до изменения бюджета.')
    if ai:
        import audit_model
        try:
            note = audit_model.complete('Дай две короткие рекомендации по проверке трафика на русском. Сравни средние за день. Не придумывай продажи, причины, заявки и ставки. Не предлагай менять бюджет. До 80 слов.',dict(сейчас=cur,ранее=prev))
            if len(note)>900:
                raise ValueError
            out.append('Гипотезы ИИ для проверки\n'+note)
        except Exception:
            out.append('Рекомендации ИИ недоступны.')
    return '\n'.join(out)
