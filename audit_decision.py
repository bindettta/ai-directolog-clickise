"""Read-only search diagnostics. Never use client-specific thresholds."""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal


def overlap(before, after):
    shared = {q for q in before.keys() & after.keys()
              if q and before[q][1] and after[q][1]}
    if not shared:
        return 'Нет общих открытых запросов с кликами. Сравните состав трафика.'
    parts = []
    for period in (before, after):
        cost, clicks, goals = (sum(period[q][i] for q in shared) for i in range(3))
        cpa = f'{cost/goals:.2f} ₽' if goals else 'нет конверсий'
        parts.append(f'{clicks} кликов, {goals} конв., CPA {cpa}')
    return (f'Общих запросов с кликами — {len(shared)}. ' + ' → '.join(parts)
            + '. Доли запросов могут отличаться. Скрытые исключены из этого сравнения.')


def search(daily, weeks, last):
    queries = defaultdict(lambda: defaultdict(lambda: [0,0,0]))
    start = min(weeks)
    for day, row in daily:
        if day < start:
            continue
        week = start + timedelta(days=((day-start).days//7)*7)
        key = ' '.join(row['Поисковый запрос'].casefold().split())
        for i, name in enumerate(('Расход, ₽','Клики','Конверсии')):
            queries[week][key][i] += Decimal(row[name].replace(',','.'))
    alerts = []
    pairs = 0
    for day in sorted(weeks):
        prev = day - timedelta(days=7)
        if prev not in weeks or (last-day).days < 6:
            continue
        c,k,g = weeks[prev]
        cost,clicks,goals = weeks[day]
        if k and clicks and c and cost and not g and not goals:
            alerts.append(f'<li>С {prev:%d.%m.%Y} за две недели {k+clicks} кликов и {c+cost:.2f} ₽ расхода без конверсий. '
                          'CPA не определён. Сверьте цели, звонки, задержку учёта и остаток бюджета.</li>')
            continue
        if not (k and clicks and c and g):
            continue
        pairs += 1
        if 0 < goals < g and cost*g <= c*goals:
            alerts.append(f'<li>С {day:%d.%m.%Y}. Конверсии {g} → {goals}, CPA {c/g:.2f} → {cost/goals:.2f} ₽. '
                          f'Клики {k} → {clicks}, CR {g/k:.2%} → {goals/clicks:.2%}. '
                          'Сверьте объём с планом и CRM. Если есть недобор, проверьте охват и конверсию до изменения бюджета.</li>')
            continue
        if goals and cost*g <= c*goals:
            continue
        checks = []
        if cost*k > c*clicks:
            checks.append('Клик дороже. Сверьте ставки, позиции, долю автотаргетинга и состав запросов. '
                          'Рост конкуренции требует независимого подтверждения.')
        if goals*k < g*clicks:
            checks.append('CR снизился. Проверьте задержку учёта, звонки, формы, работу сайта и намерение пользователей.')
        alerts.append(f'<li>С {day:%d.%m.%Y}. ' + ' '.join(checks) + ' '
                      + overlap(queries[prev],queries[day]) + '</li>')
    if not pairs and not alerts:
        return '<p>Для оценки изменения CPA нужны соседние недели с кликами и конверсии в базовой неделе.</p>'
    if not alerts:
        return '<p>В сравнимых парах роста CPA нет. Если стоимость и объём качественных обращений устраивают, сохраните настройки.</p>'
    return ('<h4>Поиск · план проверки</h4><ol>' + ''.join(alerts) +
            '</ol><p>Сначала сверьте уникальные обращения с CRM и допустимую стоимость. '
            'Разовый рост или мало событий — повод наблюдать. Если ухудшение сохраняется после проверки учёта, '
            'проверьте одно изменение с согласованным лимитом. Перезапуск обсуждайте с владельцем только '
            'после проверки текущих настроек. Сохраните исходные показатели и заранее определите условие остановки теста.</p>')
