"""Owner-only offline A/B review. No advertising API writes."""
import csv
import json
import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path

TYPES = ('Целевые','Узкие','Широкие','Альтернативные','Сопутствующие')
HEADER = 'Вариант;Категория;Расход;Заявки;Качественные;Продажи;Маржа;Возвраты'


def evaluate(data):
    sets = {}
    for arm in 'AB':
        groups = data[arm]
        if not isinstance(groups,list) or not groups or not all(isinstance(g,list) and g for g in groups):
            raise ValueError
        cats = [c for g in groups for c in g]
        if not set(cats) <= set(TYPES) or len(set(cats)) != len(cats) or len(groups) not in (1,len(cats)):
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
        if cat not in sets[arm] or len(fields)!=6 or not all(v.isdecimal() and len(v)<=12 for v in fields):
            raise ValueError
        sets[arm].remove(cat)
        cost,leads,good,sales,margin,refund = nums = list(map(int,fields))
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
    return dict(result=result,summary='\n'.join(details+[reason]),profit=profit)


def review(data,root):
    if data is not None:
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
            data[key]=data[key].strip()
    root.mkdir(mode=0o700,parents=True,exist_ok=True)
    with closing(sqlite3.connect(root/'ab.sqlite3')) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS rounds(name TEXT, ref TEXT, body TEXT, UNIQUE(name,ref))')
        if data is not None:
            body={k:data[k] for k in ('name','round','note','A','B','csv','confirmed','ready')}
            db.execute('INSERT INTO rounds VALUES(?,?,?)',(data['name'],data['round'],json.dumps(dict(body,**score,date=date.today().isoformat()),ensure_ascii=False)))
        return [json.loads(row[0]) for row in db.execute('SELECT body FROM rounds ORDER BY rowid DESC LIMIT 100')]


def handle(h):
    if h.command=='GET' and h.path=='/owner/autotarget':
        return h.reply(Path(__file__).with_name('ab_panel.html').read_bytes())
    try:
        data=None
        if h.command=='POST':
            n=int(h.headers.get('Content-Length',0))
            if not 0<n<=2000000 or h.headers.get_content_type()!='application/json':
                raise ValueError
            data=json.loads(h.rfile.read(n))
            if not isinstance(data,dict):
                raise ValueError
        output=review(data,Path.home()/'.local/share/aidirectolog')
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
