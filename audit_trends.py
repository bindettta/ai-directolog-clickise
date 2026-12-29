"""Compare complete seven-day windows without assuming a strategy history."""
from collections import defaultdict
import audit_decision
from datetime import datetime, timedelta
from decimal import Decimal
from html import escape


def ratio(a, b):
    return f"{a/b:.2f}" if b else "—"


def table(records):
    out = ['<div style="overflow:auto"><table><tr><th>Период или источник</th>'
           '<th>Расход, ₽</th><th>Клики</th><th>Цели</th><th>CPC, ₽</th><th>CR, %</th><th>CPA, ₽</th></tr>']
    for label, (cost, clicks, goals) in records:
        out.append(f'<tr><td>{label}</td><td>{cost:.2f}</td><td>{clicks}</td><td>{goals}</td>'
                   f'<td>{ratio(cost,clicks)}</td><td>{ratio(100*goals,clicks)}</td>'
                   f'<td>{ratio(cost,goals)}</td></tr>')
    return ''.join(out) + '</table></div>'


def render(rows, events=''):
    by_day = defaultdict(lambda: [0,0,0])
    sources = defaultdict(lambda: [0,0,0])
    daily = []
    dated = True
    for row in rows:
        try:
            day = datetime.strptime(row.get('День',''), '%d.%m.%Y').date()
        except ValueError:
            dated = False
            day = None
        daily.append((day, row))
        source = row.get('Тип условия показа')
        if source not in ('Автотаргетинг','Фраза'):
            source = 'Прочее'
        for i,key in enumerate(('Расход, ₽','Клики','Конверсии')):
            value = Decimal(row[key].replace(',','.'))
            by_day[day][i] += value
            sources[source][i] += value
    out = []
    if len(sources)>1:
        out.extend(['<h3>Условия показа за весь период</h3>', table(sources.items())])
    if events.strip():
        out.append('<h4>История со слов специалиста</h4><article style="white-space:pre-wrap">'+escape(events)+'</article>')
    if not dated:
        return ''.join(out) + '<p>Для сравнения недель добавьте столбец «День» в формате ДД.ММ.ГГГГ.</p>'
    active = sorted(d for d,v in by_day.items() if any(v))
    if not active:
        return ''.join(out)
    start, last = active[0], active[-1]
    weeks = defaultdict(lambda: [0,0,0])
    for d in active:
        week = start + timedelta(days=((d-start).days//7)*7)
        for i,v in enumerate(by_day[d]):
            weeks[week][i] += v
    records, changes = [], []
    previous = None
    for day, values in weeks.items():
        end = min(day + timedelta(days=6), last)
        label = f'{day:%d.%m.%y}–{end:%d.%m.%y}'
        full = (end-day).days == 6
        records.append((label if full else label+' (часть недели)',values))
        cost, clicks, goals = values
        if full and previous == day-timedelta(days=7) and clicks:
            c,k,g = weeks[previous]
            if k and g and c and (not goals or cost*g > c*goals):
                detail = (f'CPA вырос в {cost*g/(c*goals):.2f} раза' if goals else 'нет конверсий')
                changes.append(f'<li>{label} · {detail}. Цена клика {ratio(c,k)} → {ratio(cost,clicks)} ₽, '
                               f'CR {ratio(100*g,k)} → {ratio(100*goals,clicks)}%.</li>')
        previous = day
    out.extend(['<h3>Динамика по 7 дней</h3><p>От первого расхода, клика или конверсии. '
                'Пустые недели пропущены. Сравниваются только соседние полные интервалы.</p>', table(records)])
    if changes:
        out.append('<h4>Где ухудшился результат</h4><ul>'+''.join(changes)+'</ul>')
    if "Поисковый запрос" in rows[0]:
        out.append(audit_decision.search(daily, weeks, last))
    out.append('<p>Сверьте даты с историей ставок, бюджета и внешних событий. Совпадение по времени '
               'не доказывает причину. Поле стратегии не показывает историю переключений. '
               'Перед изменениями проверьте объём данных и задержку конверсий.</p>')
    return ''.join(out)
