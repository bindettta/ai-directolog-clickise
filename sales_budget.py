"""Decision journal and comparison of consecutive closed cohorts."""
from contextlib import closing
from datetime import date, timedelta
from html import escape
import json
import sqlite3
import sales_patterns


def snapshot(db, project, start, end):
    rows = db.execute('SELECT campaign,payload FROM reports WHERE project=? AND start=? AND end=? ORDER BY rowid DESC',
                      (project, start.isoformat(), end.isoformat()))
    latest = {}
    for name, payload in rows:
        if name not in latest:
            latest[name] = json.loads(payload)
    return latest


def net(v):
    return v['margin'] + v['extra'] - v['refund'] - v['spent']


def plan(current, previous, floor=None, room=None, *, selected=None):
    if len(current)<2:
        return 'Добавьте вторую кампанию этого проекта за те же даты.'
    if any(not closed or v['handled'] != v['leads'] for v,closed in current.values()):
        return 'Не переносить бюджет. Есть незакрытые периоды или необработанные заявки.'
    if not current.keys() <= previous.keys():
        return 'Нужны отчёты по тем же кампаниям за предыдущий период той же длины.'
    donors, receivers = [], []
    for name,(v,_) in current.items():
        old, closed = previous[name]
        if not closed or old['handled'] != old['leads']:
            return 'Предыдущий период ещё не закрыт. Дождитесь обработки и оплат.'
        if min(v['spent'],old['spent'])<=0:
            continue
        if max(net(v),net(old))<0 and min(v['leads'],old['leads'])>=10:
            donors.append((net(v)/v['spent'],name))
        if min(x['margin']-x['refund']-x['spent'] for x in (old,v))>0 and min(old['paid'],v['paid'])>=5:
            if v['spent']>old['spent'] and net(v)<=net(old):
                continue
            receivers.append((min(net(x)/x['spent'] for x in (old,v)),name))
    if not donors or not receivers:
        return 'Оставить бюджет без изменений. Данных для устойчивой пары недостаточно.'
    source, target = min(donors)[1], max(receivers)[1]
    a,b = current[source][0]['spent'],current[target][0]['spent']
    if selected is not None:
        selected.update(source=source,target=target)
    pair = f'Из «{source}» в «{target}». '
    if floor is None or room is None:
        return pair+'Для расчёта задайте минимум первой кампании и допустимую прибавку второй.'
    step = min(a//10,b//10,a-floor,room)
    if step<=0:
        return pair+'Не переносить. Нет запаса в заданных пределах.'
    if selected is not None:
        selected['step']=step
    return (pair+f'Пробный перенос {step} ₽ на следующий равный период. '
            f'«{source}» {a} → {a-step} ₽, «{target}» {b} → {b+step} ₽. '
            f'Итого по паре {a+b} ₽. До запуска проверьте фактические лимиты и спрос. '
            'После закрытия оплат сравните общий остаток за равный срок. При ухудшении верните прежнее распределение.')


def outcome(db, row):
    if row['state']=='skipped':
        return 'Не переносили',None
    if row['state']=='proposed':
        return 'Выполнение не подтверждено',None
    keys=(row['source'],row['target'])
    before=snapshot(db,row['project'],date.fromisoformat(row['start']),date.fromisoformat(row['end']))
    if [before.get(k) for k in keys]!=json.loads(row['baseline']):
        return 'Исходный отчёт изменился. Нужна повторная проверка',None
    after=snapshot(db,row['project'],date.fromisoformat(row['since']),date.fromisoformat(row['until']))
    if any(k not in after or not after[k][1] or after[k][0]['handled']!=after[k][0]['leads'] for k in keys):
        return 'Ждём два закрытых отчёта и обработку всех заявок',None
    for k,change in zip(keys,(-row['amount'],row['amount'])):
        if after[k][0]['spent']!=before[k][0]['spent']+change:
            return 'Фактические расходы отличаются от плана. Вывод отложен',None
    a,b=(sum(net(period[k][0]) for k in keys) for period in (before,after))
    return f'Общий остаток {a} → {b} ₽, изменение {b-a:+} ₽',b-a


def journal(path, project, start, end, selected, current, form):
    controls=[]
    warning=''
    with closing(sqlite3.connect(path)) as db,db:
        db.row_factory=sqlite3.Row
        db.execute("""CREATE TABLE IF NOT EXISTS transfers(
            id INTEGER PRIMARY KEY,project TEXT,start TEXT,end TEXT,source TEXT,target TEXT,
            amount INTEGER,baseline TEXT,since TEXT,until TEXT,state TEXT DEFAULT 'proposed',
            UNIQUE(project,start,end,source,target,amount,baseline))""")
        sales_patterns.setup(db)
        db.execute('BEGIN IMMEDIATE')
        if form.get('action')=='decision':
            state=form.get('state')
            if state not in ('applied','skipped'):
                raise ValueError
            db.execute("""UPDATE transfers SET state=? WHERE id=? AND project=? AND end<=?
                        AND state='proposed' AND (?='skipped' OR NOT EXISTS
                        (SELECT 1 FROM transfers t WHERE t.project=transfers.project
                        AND t.state='applied' AND t.since<=transfers.until AND t.until>=transfers.since
                        AND (t.source IN (transfers.source,transfers.target)
                        OR t.target IN (transfers.source,transfers.target))))""",
                       (state,form['id'],project,end.isoformat(),state))
            if not db.execute('SELECT changes()').fetchone()[0]:
                controls.append('<p>Статус не изменён. Проверьте уже отмеченные переносы.</p>')
        def records():
            return db.execute('SELECT * FROM transfers WHERE project=? AND end<=? ORDER BY end DESC,id DESC',
                              (project,end.isoformat())).fetchall()
        pair=(selected.get('source'),selected.get('target'))
        for row in records():
            if row['state']!='applied' or not set(pair).intersection((row['source'],row['target'])):
                continue
            if row['until']>end.isoformat():
                warning='Не повторять перенос до конца текущего наблюдения.'
                break
            if row['until']>=start.isoformat():
                _,delta=outcome(db,row)
                if delta is None:
                    warning='Сначала сверьте итог предыдущего переноса.'
                elif delta<=0 and pair==(row['source'],row['target']):
                    warning='Прошлый перенос не улучшил общий остаток. Не повторять в этом раунде. Проверьте спрос и возможность отката.'
                if warning:
                    break
        if not warning and selected.get('step'):
            period=end-start+timedelta(days=1)
            db.execute("""INSERT OR IGNORE INTO transfers
                (project,start,end,source,target,amount,baseline,since,until)
                VALUES(?,?,?,?,?,?,?,?,?)""",
                (project,start.isoformat(),end.isoformat(),*pair,selected['step'],
                 json.dumps([current[k] for k in pair]),(end+timedelta(days=1)).isoformat(),
                 (end+period).isoformat()))
        summary=sales_patterns.patterns(db,project,start,end,pair,outcome)
        for row in records()[:30]:
            text,delta=outcome(db,row)
            line=(f"№{row['id']} · {row['source']} → {row['target']} · {row['amount']} ₽ · "
                  f"{row['since']} — {row['until']} · {text}")
            controls.append('<p>'+escape(line)+'</p>')
            if row['state']=='proposed':
                controls.append('<form method="post"><input type="hidden" name="action" value="decision">')
                for k,v in dict(project=project,start=start.isoformat(),end=end.isoformat(),id=row['id']).items():
                    controls.append(f'<input type="hidden" name="{k}" value="{escape(str(v))}">')
                controls.append('<button name="state" value="applied">Уже перенёс вручную</button> <button name="state" value="skipped">Не переносил</button></form>')
    if controls:
        controls.insert(0,'<h2>История решений</h2><p>До 30 расчётов. Кнопки только отмечают факт. Сравнение периодов не доказывает причину изменения.</p>')
    return warning,summary+''.join(controls)


def panel(path, form):
    start,end = (date.fromisoformat(form[k]) for k in ('start','end'))
    try:
        prior_end = start-timedelta(days=1)
        prior_start = prior_end-(end-start)
    except OverflowError:
        return ''
    project=form['project'].strip()
    with closing(sqlite3.connect(path)) as db:
        current=snapshot(db,project,start,end)
        previous=snapshot(db,project,prior_start,prior_end)
    parts=['<section><h2>Проверка бюджета</h2>',
           f'<p>Последние версии отчётов. Сравнение с {prior_start} — {prior_end}.</p>']
    for name,(v,closed) in current.items():
        amount=net(v)
        status='предварительно' if not closed or v['handled']<v['leads'] else 'закрыто'
        text=f'{name} · остаток {amount} ₽ · {status}. '
        if name in previous:
            text+=f'Изменение {amount-net(previous[name][0]):+} ₽. '
        if v['refund']:
            text+=f'Возвраты уменьшили маржу на {v["refund"]} ₽. '
        if amount<0:
            text+=f'До покрытия рекламы не хватает {-amount} ₽. '
        if amount>0 and amount<=v['extra']:
            text+='Без повторных продаж положительного остатка нет.'
        parts.append('<p>'+escape(text)+'</p>')
    selected={}
    message=plan(current,previous,selected=selected)
    if selected and form.get('action')=='budget' and any(form.get(k)!=v for k,v in selected.items()):
        message='Пара кампаний изменилась. Перепроверьте ограничения. '+message
    elif selected and form.get('action')=='budget':
        try:
            limits=[int(form[k]) for k in ('floor','room')]
            if min(limits)<0:
                raise ValueError
            message=plan(current,previous,*limits,selected=selected)
        except (ValueError,KeyError):
            message='Укажите два неотрицательных целых числа.'
    warning,history=journal(path,project,start,end,selected,current,form)
    selected.pop('step',None)
    if warning:
        message=warning
        selected.clear()
    parts.append('<strong>'+escape(message)+'</strong>')
    if selected:
        parts.append('<form method="post"><input type="hidden" name="action" value="budget">')
        for k,v in selected.items():
            parts.append(f'<input type="hidden" name="{k}" value="{escape(v)}">')
        for k in ('project','start','end'):
            parts.append(f'<input type="hidden" name="{k}" value="{escape(form[k])}">')
        parts.append("""<label>Минимальный бюджет первой кампании для обучения, ₽ за период<input type="number" min="0" required name="floor"></label>
<label>Допустимая прибавка второй, ₽ за период<input type="number" min="0" required name="room"></label>
<button>Сохранить расчёт без запуска</button></form>""")
    parts.append('<p>Пробные правила для двух закрытых периодов. У первой кампании убыток и от 10 заявок в каждом, у второй от 5 оплат и положительный остаток даже без повторов. Шаг до 10% расхода каждой. Это ориентир для теста, статистическая значимость не проверяется.</p></section>')
    return ''.join(parts)+history
