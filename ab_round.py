"""Owner-only offline A/B review. No advertising API writes."""
import csv
import ab_patterns as patterns
from ab_csv import numbers, ImportIssue
import json
import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path

TYPES = ('Целевые','Узкие','Широкие','Альтернативные','Сопутствующие')
HEADER = 'Вариант;Категория;Расход;Заявки;Качественные;Продажи;Маржа;Возвраты'


def evaluate(data):
    patterns.validate(data)
    sets = {}
    for arm in 'AB':
        groups = data[arm]
        if not isinstance(groups,list) or not groups or not all(isinstance(g,list) and g for g in groups):
            raise ValueError
        cats = [c for g in groups for c in g]
        if not set(cats) <= set(TYPES if data["kind"]==patterns.AUTO else (arm,)) or len(set(cats)) != len(cats) or len(groups) not in (1,len(cats)):
            raise ValueError
        sets[arm] = set(cats)
    if sets['A']==sets['B'] and len(data['A'])==len(data['B']):
        raise ValueError
    if sets['A']!=sets['B'] and min(map(len,sets.values()))>1 and (len(data['A'])==1)!=(len(data['B'])==1):
        raise ValueError
    rows = csv.reader(data['csv'].strip().lstrip('\ufeff').splitlines(), delimiter=';', strict=True)
    if next(rows,None)!=HEADER.split(';'):
        raise ValueError
    totals = {k:[0]*6 for k in 'AB'}
    details = []
    for arm,cat,*fields in rows:
        if cat not in sets[arm] or len(fields)!=6:
            raise ValueError
        sets[arm].remove(cat)
        cost,leads,good,sales,margin,refund = nums = numbers(fields)
        if not sales<=good<=leads or refund>margin or (not sales and margin):
            raise ValueError
        totals[arm] = [a+b for a,b in zip(totals[arm],nums)]
        details.append(f'{arm} · {cat} · расход {cost} ₽ · качественные {good}/{leads} · продаж {sales} · итог {margin-refund-cost} ₽')
    if any(sets.values()):
        raise ValueError
    profit = {}
    for arm,(cost,leads,good,sales,margin,refund) in totals.items():
        profit[arm] = margin-refund-cost
        cpl = f'{cost/good:.2f} ₽' if good else 'нет данных'
        details.append(f'{arm} · итог {profit[arm]} ₽ · цена качественной заявки {cpl}')
    best = max(profit,key=profit.get)
    result = 'Нет вывода'
    reason = 'Нет подтверждённого преимущества по прибыли. Сохранить контроль.'
    if not all(t[0] for t in totals.values()) or data.get('ready') is not True:
        reason = 'Проверьте расходы, разделение аудитории, срок и отложенные оплаты.'
    elif max(profit.values())<=0:
        reason = 'Оба варианта без прибыли. Пересмотреть экономику до нового расхода.'
    elif profit['A']!=profit['B'] and data.get('confirmed')==best:
        result = best
        reason = 'Преимущество совпало с указанным значимым результатом.'
    return dict(result=result,summary='\n'.join(details+[reason]),profit={k:float(v) for k,v in profit.items()})


def review(data,root):
    if data is not None:
        patterns.validate(data)
        from ab_import import prepare
        info = prepare(data, HEADER) if 'crm' in data else ''
        score = evaluate(data)
        if info:
            score['summary'] = info+'\n'+score['summary']
            score['source'] = {k:data[k] for k in ('ids','start','end','sync')}
        if not data.get('save'):
            return score
        for key,limit in [('name',80),('round',80),('note',300)]:
            if not isinstance(data[key],str) or not 0<len(data[key].strip())<=limit:
                raise ValueError
            data[key]=patterns.clean(data[key],limit)
    root.mkdir(mode=0o700,parents=True,exist_ok=True)
    with closing(sqlite3.connect(root/'ab.sqlite3')) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS rounds(name TEXT, ref TEXT, body TEXT, UNIQUE(name,ref))')
        if data is not None:
            body={k:data[k] for k in ('name','round','note','A','B','csv','confirmed','ready')}
            body.update(kind=data['kind'],niche=data['niche'],project=data['project'],single=data.get('single') is True)
            if data['kind']!=patterns.AUTO:
                body.update(labelA=data['labelA'],labelB=data['labelB'])
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='trials'").fetchone():
                active=db.execute('SELECT project FROM trials WHERE name=? AND ref=?',(data['name'],data['round'])).fetchone()
                if active and (active[0]!=data['project'] or data.get('ready') is not True):
                    raise ImportIssue('Сверьте проект и завершение оплат. Для промежуточного результата используйте расчёт без записи.')
            db.execute('INSERT INTO rounds VALUES(?,?,?)',(data['name'],data['round'],json.dumps(dict(body,**score,date=date.today().isoformat()),ensure_ascii=False)))
        return [json.loads(row[0]) for row in db.execute('SELECT body FROM rounds ORDER BY rowid DESC LIMIT 100')]


def track(data,root,today):
    if data.get('startedConfirmed') is not True:
        raise ImportIssue('Подтвердите фактический запуск в Директе.')
    project,name,ref=(patterns.clean(data[k],80) for k in ('project','name','round'))
    start=date.fromisoformat(data['started'])
    days,lag=data['days'],data['lag']
    if not all((project,name,ref)) or start>today or any(type(n) is not int for n in (days,lag)) or not 1<=days<=365 or not 0<=lag<=365:
        raise ImportIssue('Проверьте проект, тест, номер, дату старта и сроки.')
    review(None,root)
    with closing(sqlite3.connect(root/'ab.sqlite3')) as db,db:
        db.execute("""CREATE TABLE IF NOT EXISTS trials(project,name,ref,started,days,lag,UNIQUE(name,ref))""")
        if db.execute('SELECT 1 FROM rounds WHERE name=? AND ref=?',(name,ref)).fetchone():
            raise sqlite3.IntegrityError
        db.execute('INSERT INTO trials VALUES(?,?,?,?,?,?)',(project,name,ref,start.isoformat(),days,lag))
    return {'ok':True}


def handle(h):
    if h.command=='GET' and h.path=='/owner/autotarget':
        return h.reply(Path(__file__).with_name('ab_panel_v2.html').read_bytes())
    try:
        data=None
        if h.command=='POST':
            n=int(h.headers.get('Content-Length',0))
            if not 0<n<=2000000 or h.headers.get_content_type()!='application/json':
                raise ValueError
            data=json.loads(h.rfile.read(n))
            if not isinstance(data,dict):
                raise ValueError
        root=Path.home()/'.local/share/aidirectolog'
        if data and data.get('action')=='track':
            from datetime import datetime
            from zoneinfo import ZoneInfo
            output=track(data,root,datetime.now(ZoneInfo('Europe/Moscow')).date())
        elif data=={'action':'reports'}:
            from ab_sales import reports
            output=reports(root)
        elif data and data.get('action') in ('patterns','hypotheses'):
            review(None,root)
            with closing(sqlite3.connect(root/'ab.sqlite3')) as db:
                from ab_hypotheses import generate
                rows=(json.loads(row[0]) for row in db.execute('SELECT body FROM rounds ORDER BY rowid DESC'))
                if data['action']=='patterns':
                    output=patterns.summaries(rows)
                elif 'report' in data:
                    from ab_sales import from_report
                    output=from_report(root,data,rows)
                else:
                    output=generate(data,rows)
        else:
            output=review(data,root)
    except ImportIssue as exc:
        h.send_response(422)
        h.send_header('Content-Type','text/plain; charset=utf-8')
        h.end_headers()
        return h.wfile.write(str(exc).encode())
    except (OSError,RuntimeError,ArithmeticError):
        return h.send_error(503)
    except sqlite3.IntegrityError:
        return h.send_error(409)
    except (ValueError,TypeError,KeyError,AttributeError,RecursionError,csv.Error):
        return h.send_error(400)
    h.send_response(200)
    h.send_header('Content-Type','application/json; charset=utf-8')
    h.send_header('Cache-Control','no-store')
    h.end_headers()
    h.wfile.write(json.dumps(output,ensure_ascii=False).encode())
