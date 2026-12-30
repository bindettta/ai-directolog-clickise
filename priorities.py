"""Read-only daily triage. Priority by issue type, then spend exposed."""
def tasks(current, previous, limit=None):
    if not current:
        return ['Проверить выгрузку и расписание. За день нет строк.']
    total = sum(v[2] for v in current.values())
    result = []
    if limit is not None and total >= limit:
        result.append(f'Сверить лимит кабинета. Расход {total:.2f} ₽ при пороге {limit:.2f} ₽.')
    queue = []
    for cid in current.keys() | previous.keys():
        old = previous.get(cid)
        if cid not in current:
            if old[1]:
                queue.append((2, -old[2], cid, 'Нет строки за день. Сверить статус, даты и расписание.'))
            continue
        views, clicks, cost = current[cid]
        if clicks > views or (cost and not clicks):
            queue.append((0,-cost,cid,'Сверить отчёт и модель оплаты до оценки цены клика.'))
            continue
        if not clicks and old and old[1]:
            queue.append((1,-old[2],cid,f'Клики {old[1]} → 0. Проверить показы, доступность и расписание.'))
            continue
        if not old or not old[1] or not clicks or old[1]>old[0]:
            continue
        ov, oc, spend = old
        checks = []
        if spend and cost*oc > spend*clicks:
            checks.append(f'Цена клика {spend/oc:.2f} → {cost/clicks:.2f} ₽. Сверить запросы и площадки.')
        if clicks*ov < oc*views:
            checks.append(f'CTR {100*oc/ov:.2f} → {100*clicks/views:.2f}%. Проверить соответствие объявления запросам.')
        if views < ov and clicks < oc:
            checks.append(f'Показы {ov} → {views}. Сверить охват и ограничения.')
        if checks:
            queue.append((2 if cost>=spend and clicks<oc else 3,-cost,cid,' '.join(checks)))
    seen = set()
    for _,_,cid,reason in sorted(queue):
        if cid not in seen:
            result.append(f'№{cid} · {reason}')
            seen.add(cid)
        if len(result)>=3:
            break
    return result or ['Сверить заявки и продажи с CRM. По трафику срочных сигналов не выявлено.']
