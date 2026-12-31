"""Private weekly checklists. Evidence is supplied by the owner, never sent to ad APIs."""
from contextlib import closing
from datetime import date, datetime, timedelta
from html import escape
from pathlib import Path
import json
import re
import sqlite3
from urllib.parse import parse_qsl
from zoneinfo import ZoneInfo

FIELDS = {
    'demand':'Спрос по одной фразе и региону за две соседние недели год назад, затем за те же недели сейчас. Четыре числа',
    'ctr':'CTR одного объявления за три недели от старой к новой, %',
    'freq':'Частота показов этого объявления за те же три недели',
    'cost':'Расход за две недели по отдельности, ₽',
    'leads':'Уникальные заявки из CRM за эти же две недели',
    'cap':'Допустимая цена заявки по экономике, ₽',
    'room':'Свободный согласованный бюджет для теста, ₽',
}
SIZES = dict(demand=4,ctr=3,freq=3,cost=2,leads=2,cap=1,room=1)


def numbers(data, key):
    parts = data.get(key,'').split()
    if not parts:
        return []
    if len(parts)!=SIZES[key] or any(not re.fullmatch(r'[0-9]{1,10}([.,][0-9]{1,4})?',x) for x in parts):
        raise ValueError(FIELDS[key])
    values = [float(x.replace(',','.')) for x in parts]
    if ((key in ('demand','leads') and any(not x.is_integer() for x in values))
            or (key=='ctr' and max(values)>100) or (key=='freq' and min(values)<1)
            or (key=='cap' and not values[0])):
        raise ValueError(FIELDS[key])
    return values


def plan(data):
    demand,ctr,freq,cost,leads,cap,room = [numbers(data,k) for k in FIELDS]
    checks = []
    risk = False
    if demand and demand[0] and demand[2]:
        a,b = (demand[1]/demand[0]-1)*100,(demand[3]/demand[2]-1)*100
        note = 'Направление повторилось. Проверьте сезонность на более длинном ряду.' if a*b>0 else 'Повторяющегося направления нет.'
        demand_text = f'Спрос год назад {a:+.1f}%, сейчас {b:+.1f}%. {note} Сверьте праздники и акции.'
        risk = b<0
    else:
        demand_text = 'Соберите динамику спроса за сопоставимые недели двух лет. При нулевой базе процент не рассчитывается.'
    if ctr and freq:
        fatigue = ctr[0]>ctr[1]>ctr[2] and freq[0]<freq[1]<freq[2]
        risk |= fatigue
        ad = f'CTR {ctr[0]:g}% → {ctr[2]:g}%, частота {freq[0]:g} → {freq[2]:g}. '
        ad += ('Возможна усталость аудитории. Проверьте объём показов, состав площадок и аудиторию. Если они сопоставимы, протестируйте новый креатив против исходного.'
               if fatigue else 'Одновременного устойчивого снижения CTR и роста частоты нет. Сверьте изменения площадок.')
    else:
        ad = 'Соберите CTR и частоту одного объявления за три полные недели. По одному CTR выгорание не определить.'
    if cost and leads and cap and min(cost)>0 and min(leads)>0:
        old,now = (c/n for c,n in zip(cost,leads))
        checks.append((0,f'Цена заявки {old:.2f} → {now:.2f} ₽ при пределе {cap[0]:g} ₽. Сверьте дубли, звонки и отложенные заявки.'))
        if max(old,now)>=cap[0] or now>old or leads[1]<leads[0]:
            growth = 'Отложите рост. Проверьте цену и объём заявок по группам, качество лидов и продажи.'
        elif not room or not room[0] or min(leads)<2 or data.get('quality')!='yes' or risk or not (ctr and freq and demand and demand[0] and demand[2]):
            growth = 'До роста подтвердите запас бюджета, достаточность выборки, качество продаж и устойчивость спроса и объявления.'
        else:
            growth = f'Кандидат на тест роста. Проверьте доступный объём трафика. Верхняя граница дополнительных расходов {room[0]:g} ₽. Согласуйте одну переменную и откат при превышении предела CPL после учёта задержки.'
    else:
        checks.append((0,'Сверьте расходы, заявки CRM и допустимый CPL. При нуле заявок проверьте цели и звонки.'))
        growth = 'Отложите масштабирование до проверки экономики и получения сопоставимых данных двух недель.'
    return checks+[(1,demand_text),(2,ad),(3,growth),(4,'Запишите результат в журнал решений. Сравните с контролем после задержки конверсий и решите, продолжать ли тест.')]


def init(db):
    db.execute('CREATE TABLE IF NOT EXISTS weeks(id INTEGER PRIMARY KEY,project TEXT,scope TEXT,monday TEXT,inputs TEXT,UNIQUE(project,scope,monday))')
    db.execute("CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY,week INTEGER,due TEXT,body TEXT,state TEXT DEFAULT 'Открыта',result TEXT DEFAULT '')")


STATES = ('Открыта','В работе','Заблокирована','Готово')


def save(db,data):
    if 'task' in data:
        state = data['state']
        result = data.get('result','').strip()
        if state not in STATES or len(result)>500 or (state in STATES[2:] and not result):
            raise ValueError('Укажите результат или причину блокировки.')
        if not db.execute('UPDATE tasks SET state=?,result=? WHERE id=? AND week=?',(state,result,data['task'],data['week'])).rowcount:
            raise ValueError('Задача не найдена.')
        return
    project,scope = data['project'].strip(),data['scope'].strip()
    if not all(0<len(x)<=90 for x in (project,scope)):
        raise ValueError('Укажите проект и кампанию.')
    monday = date.fromisoformat(data['monday'])
    if monday.weekday()!=0:
        raise ValueError('Выберите понедельник.')
    items = plan(data)
    inputs = {k:data.get(k,'') for k in (*FIELDS,'quality')}
    cur = db.execute('INSERT OR IGNORE INTO weeks(project,scope,monday,inputs) VALUES(?,?,?,?)',
                     (project,scope,str(monday),json.dumps(inputs)))
    if not cur.rowcount:
        raise ValueError('План уже существует. Отметки сохранены.')
    db.executemany('INSERT INTO tasks(week,due,body) VALUES(?,?,?)',
                   [(cur.lastrowid,str(monday+timedelta(days=i)),body) for i,body in items])


def followup(db, project, scope, day, current):
    start = date.fromisoformat(day)
    if start.toordinal() <= 7:
        return ''
    prev = str(start - timedelta(days=7))
    row = db.execute('SELECT id,inputs FROM weeks WHERE project=? AND scope=? AND monday=?',
                     (project,scope,prev)).fetchone()
    if not row:
        return ''
    old = json.loads(row[1])
    cost, leads = numbers(current,'cost'), numbers(current,'leads')
    before, base = numbers(old,'cost'), numbers(old,'leads')
    done = db.execute("SELECT COUNT(*) FROM tasks WHERE week=? AND state='Готово'",(row[0],)).fetchone()[0]
    title = f'<article><strong>Контроль недели с {prev}</strong> · закрыто задач {done}. '
    if not all((cost,leads,before,base)):
        note = 'Нужны расход и заявки CRM за обе недели.'
    elif (cost[0],leads[0]) != (before[1],base[1]):
        note = 'Данные общей недели расходятся. Сверьте дозревшие заявки, период и атрибуцию.'
    else:
        def cpl(i):
            return f'{cost[i]/leads[i]:.2f} ₽' if leads[i] else 'нет заявок'
        note = (f'Расход {cost[0]:.2f} → {cost[1]:.2f} ₽. Заявки {int(leads[0])} → {int(leads[1])}. '
                f'CPL {cpl(0)} → {cpl(1)}. ')
        cap = numbers(current,'cap')
        if not done or current.get('quality')!='yes' or old.get('quality')!='yes':
            note += 'До вывода подтвердите выполнение работ, сопоставимость и качество заявок.'
        elif not cap or not all(cost):
            note += 'Сверьте расходы и допустимую цену заявки.'
        elif not leads[1] or cost[1] > cap[0]*leads[1]:
            note += 'Остановить рост и проверить воронку.'
        elif cost[1]>cost[0] and leads[1]<=leads[0]:
            note += 'Расход вырос без прироста заявок. Отложить увеличение бюджета.'
        elif cost[1]>cost[0]:
            marginal = (cost[1]-cost[0])/(leads[1]-leads[0])
            note += f'Расход на дополнительную заявку {marginal:.2f} ₽. '
            note += 'Выше цели. Остановить рост.' if marginal>cap[0] else 'Повторить замер после окна атрибуции.'
        else:
            note += 'Сверьте результат с контрольной группой и продажами.'
    return title+note+' Динамика сама по себе не доказывает эффект изменений.</article>'


def page(db,today,note=''):
    from owner_dashboard import STYLE
    monday = today+timedelta(days=(-today.weekday())%7)
    out = [f'<meta charset=utf-8><meta name="viewport" content="width=device-width,initial-scale=1"><style>{STYLE}',
           'input,select{padding:9px;max-width:100%;font:inherit;box-sizing:border-box}label{display:block;margin:10px 0}main{overflow-wrap:anywhere}</style>',
           '<a href="/owner/insights#planning">Прогноз</a> <a href="/owner/history">Журнал решений</a><h1>План на неделю</h1>',
           '<p>По одной кампании и выбранному объявлению. Заполните известные показатели за полные недели от старой к новой через пробел. Пропуски станут задачами. Изменения в Директ не отправляются.</p>']
    if note:
        out.append('<aside>'+escape(note)+'</aside>')
    out.append(f'<main><form method="post"><label>Проект <input required name=project maxlength=90></label><label>Кампания и объявление <input required name=scope maxlength=90></label><label>Понедельник <input type=date name=monday value="{monday}" required></label>')
    for key,label in FIELDS.items():
        out.append(f'<label>{label} <input name="{key}" maxlength=80></label>')
    out.append('<label><input type=checkbox name=quality value=yes>Проверены продажи, качество заявок, объём данных и сопоставимость периодов</label><button>Составить и сохранить план</button></form></main>')
    for key,project,scope,day,raw in db.execute('SELECT * FROM weeks ORDER BY monday DESC,id DESC'):
        rows = db.execute('SELECT * FROM tasks WHERE week=? ORDER BY due',(key,)).fetchall()
        done = sum(r[4]=='Готово' for r in rows)
        out.append(f'<main><h2>{escape(project)} · {escape(scope)}</h2>С {day} · выполнено {done} из {len(rows)}<details><summary>Исходные данные</summary>')
        values=json.loads(raw)
        out.extend(f'<p>{label} — {escape(values[k])}</p>' for k,label in FIELDS.items() if values[k])
        out.append('</details>')
        out.append(followup(db,project,scope,day,values))
        for tid,_,due,body,state,result in rows:
            late = ' · Просрочено' if due<str(today) and state!='Готово' else ''
            out.append(f'<article><strong>{due}{late}</strong><p>{escape(body)}</p><form method=post><input type=hidden name=week value="{key}"><input type=hidden name=task value="{tid}"><select name=state>')
            out.extend(f'<option {"selected" if x==state else ""}>{x}</option>' for x in STATES)
            out.append(f'</select><label>Результат или препятствие <input name=result maxlength=500 value="{escape(result)}"></label><button>Сохранить статус</button></form></article>')
        out.append('</main>')
    return ''.join(out).encode()


def handle(handler):
    folder=Path.home()/'.local/share/aidirectolog'
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    with closing(sqlite3.connect(folder/'weekly.sqlite3')) as db:
        init(db)
        today=datetime.now(ZoneInfo('Europe/Moscow')).date()
        if handler.command=='POST':
            try:
                size=int(handler.headers.get('Content-Length',0))
                if not 0<size<=16384:
                    raise ValueError
                data=dict(parse_qsl(handler.rfile.read(size).decode(),max_num_fields=16))
                with db:
                    save(db,data)
            except (ValueError, KeyError, OverflowError) as exc:
                return handler.reply(page(db,today,'Проверьте ввод. '+str(exc)),400)
            handler.send_response(303)
            handler.send_header('Location','/owner/week')
            return handler.end_headers()
        return handler.reply(page(db,today))
