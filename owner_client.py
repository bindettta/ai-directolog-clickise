"""One owner workspace per account and campaign, backed by existing journals."""
from contextlib import ExitStack, closing
from datetime import datetime, timedelta
from html import escape
import json
from pathlib import Path
import re
import sqlite3
from urllib.parse import parse_qsl
from zoneinfo import ZoneInfo
import campaign_memory as memory
import memory_advice
import advice_followup
import owner_history as history
import weekly_plan as weekly
from owner_dashboard import STYLE


def connect(stack, root):
    clients, weeks, tests = [stack.enter_context(closing(sqlite3.connect(root/(name+'.sqlite3'))))
                             for name in ('clients','weekly','history')]
    clients.execute('CREATE TABLE IF NOT EXISTS clients(id INTEGER PRIMARY KEY,name TEXT,login TEXT,campaign TEXT,goal TEXT,UNIQUE(login,campaign))')
    memory.init(clients)
    advice_followup.init(clients)
    weekly.init(weeks)
    history.init(tests)
    return clients,weeks,tests


def create(db,d):
    name,login,campaign,goal=[d[k].strip() for k in ('name','login','campaign','goal')]
    if not (0<len(name)<=50 and 0<len(goal)<=300 and re.fullmatch(r'[a-zA-Z0-9._-]{1,37}',login)
            and re.fullmatch('[1-9][0-9]{0,15}',campaign) and '·' not in name):
        raise ValueError
    with db:
        db.execute('INSERT OR IGNORE INTO clients(name,login,campaign,goal) VALUES (?,?,?,?)',(name,login,campaign,goal))
    return db.execute('SELECT id FROM clients WHERE login=? AND campaign=?',(login,campaign)).fetchone()[0]


def plans(db,project,campaign):
    for key,body in db.execute('SELECT id,body FROM plans ORDER BY id DESC'):
        p=json.loads(body)
        if p['project']==project and p['campaign']==campaign:
            yield key,p


def save(weeks,tests,client,d,today):
    project,login,campaign,_=client
    action=d['action']
    if action=='week':
        fields={k:d.get(k,'') for k in (*weekly.FIELDS,'quality','monday')}
        with weeks:
            weekly.save(weeks,dict(fields,project=project,scope=campaign))
    elif action=='task':
        if not weeks.execute('SELECT 1 FROM weeks WHERE id=? AND project=? AND scope=?',(d['week'],project,campaign)).fetchone():
            raise ValueError
        with weeks:
            weekly.save(weeks,d)
    elif action in ('test','result'):
        if action=='test':
            fields={k:d[k] for k in history.PLAN if k not in ('project','campaign','cost')}
            fields.update(project=project,campaign=campaign)
        else:
            if not any(str(key)==d['id'] for key,_ in plans(tests,project,campaign)):
                raise ValueError
            fields={k:d[k] for k in (*history.RESULT,'id') if k!='cost'}
        if d.get('direct')=='yes':
            if (Path.home()/'.secrets/aidirectolog-login').read_text().strip()!=login:
                raise ValueError('account')
            fields['direct']='yes'
        if d.get('cost'):
            fields['cost']=d['cost']
        with tests:
            history.save(tests,fields,today)
    else:
        raise ValueError


def card(weeks,tests,client,today):
    project,login,campaign,goal=client
    rows=weeks.execute('SELECT id,monday FROM weeks WHERE project=? AND scope=? ORDER BY monday DESC',(project,campaign)).fetchall()
    experiments=list(plans(tests,project,campaign))
    monday=today+timedelta(days=(-today.weekday())%7)
    out=[f'<h1>{escape(project)} · №{campaign}</h1><p>Цель — {escape(goal)}</p>',
         '<nav><a href="/owner/market">Конкуренты</a><a href="/owner/insights#planning">Прогноз</a><a href="/owner/telegram">Настроить Telegram</a></nav>',
         '<p>Регистрация карточки не даёт доступ к Директу. Импорт доступен только для совпадающего логина. Настройки рекламы не меняются.</p>',
         '<main><h2>1. План недели</h2><details><summary>Составить план</summary><form method=post>',
         f'<label>Понедельник<input name=monday type=date value="{monday}" required></label>Числа за полные недели через пробел. Пропуски станут задачами.']
    out.extend(f'<label>{label}<input name={k} maxlength=80></label>' for k,label in weekly.FIELDS.items())
    out.append('<label><input type=checkbox name=quality value=yes>Проверены продажи, выборка и сопоставимость</label><button name=action value=week>Записать план</button></form></details>')
    for wid,start in rows:
        jobs=weeks.execute('SELECT id,due,body,state,result FROM tasks WHERE week=? ORDER BY due',(wid,)).fetchall()
        out.append(f'<details><summary>С {start} · готово {sum(j[3]=="Готово" for j in jobs)} из {len(jobs)}</summary>')
        for tid,due,body,state,result in jobs:
            out.append(f'<form method=post><input type=hidden name=week value={wid}><input type=hidden name=task value={tid}><p>{due} · {escape(body)}</p><select name=state>')
            out.extend(f'<option {"selected" if x==state else ""}>{x}</option>' for x in weekly.STATES)
            out.append(f'</select><label>Итог или препятствие<input name=result value="{escape(result)}" maxlength=500></label><button name=action value=task>Сохранить</button></form>')
        out.append('</details>')
    out.append('</main><main><h2>2. Изменения и контроль</h2><details><summary>Записать тест</summary><form method=post>')
    out.append(history.fields({k:v for k,v in history.PLAN.items() if k not in ('project','campaign')}))
    out.append('<button name=action value=test>Сохранить условия</button></form></details></main>')
    for key,p in experiments:
        out.append(f'<main><h3>{escape(p["change"])} · {escape(p["start"])}</h3><p>Причина — {escape(p["reason"])}. Лимит {escape(p["budget"])} ₽. Откат — {escape(p["undo"])}</p>')
        out.append(f'<details><summary>Внести результат</summary><form method=post><input type=hidden name=id value={key}>'+history.fields(history.RESULT,'_login' in p)+'<button name=action value=result>Сравнить</button></form></details>')
        obs=tests.execute('SELECT body,verdict FROM observations WHERE plan=? ORDER BY rowid DESC LIMIT 1',(key,)).fetchone()
        if obs:
            r=json.loads(obs[0])
            verdict=obs[1].split(" После согласования сверьте текущие настройки",1)[0]
            report=(f'{project.rsplit(" · ",1)[0]} · кампания №{campaign}\nТест с {p["start"]} по {r["end"]}\n'
                    f'До · {p["cost"]} ₽, заявок {p["leads"]} за {p["days"]} дн.\nПосле · {r["cost"]} ₽, заявок {r["leads"]}.\n'+verdict)
            out.append(f'<p>Внутренний вывод — {escape(r["lesson"])}</p><h3>3. Черновик для клиента</h3><textarea rows=8>{escape(report)}</textarea><small>Проверьте цифры и актуальность данных CRM. Правки черновика действуют до обновления страницы. Отправки нет.</small>')
        out.append('</main>')
    return ''.join(out)


def connections(root,client):
    project,login,_,_=client
    notes=[]
    for name,query,arg in [
            ('telegram','SELECT phase FROM pairing WHERE login=?',login),
            ('reviews',"SELECT count(*),sum(grade='Верно'),sum(grade='Опасно') FROM reviews WHERE project=?",project)]:
        path=root/(name+'.sqlite3')
        if not path.is_file():
            continue
        try:
            with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
                row=db.execute(query,(arg,)).fetchone()
            if row and name=='telegram':
                notes.append('Telegram · чат подтверждён, расписание проверьте отдельно' if row[0]=='ready' else 'Telegram · подключение не подтверждено')
            elif row and row[0]:
                notes.append(f'Оценки по проекту · верно {row[1]} из {row[0]}, опасно {row[2]}')
        except sqlite3.Error:
            notes.append('Не удалось прочитать журнал '+name)
    return '<aside>'+' · '.join(notes)+'</aside>' if notes else ''


def handle(h):
    root=Path.home()/'.local/share/aidirectolog'
    root.mkdir(mode=0o700,parents=True,exist_ok=True)
    today=datetime.now(ZoneInfo('Europe/Moscow')).date()
    with ExitStack() as stack:
        db,weeks,tests=connect(stack,root)
        cid=h.path.partition('?id=')[2]
        client=None
        if cid:
            row=db.execute('SELECT name,login,campaign,goal FROM clients WHERE id=?',(cid,)).fetchone()
            if not row:
                return h.send_error(404)
            client=(row[0]+' · '+row[1],*row[1:])
        fragment=''
        if h.command=='POST':
            try:
                size=int(h.headers.get('Content-Length',0))
                if not 0<size<=32768:
                    raise ValueError
                data=dict(parse_qsl(h.rfile.read(size).decode(),keep_blank_values=True,max_num_fields=35))
                if client and data.get('action')=='compare_rec':
                    import outcome_check
                    try:
                        report=outcome_check.compare(db,cid,data,today,root,Path.home()/'.secrets')
                    except Exception:
                        report='Нет полного сравнения. Проверьте кабинет, счётчик, цель и доступность обоих отчётов.'
                    return h.reply((f'<meta charset=utf-8><style>{STYLE}</style><a href="/owner/client?id={cid}#follow">К проверкам</a><main><h2>Кампания №{escape(client[2])}</h2><p>'+escape(report).replace('\n','</p><p>')+'</p></main>').encode())
                if client and data.get('action')=='calculate':
                    import decision_math
                    result=decision_math.render(decision_math.calculate(data))
                    return h.reply((f'<meta charset=utf-8><style>{STYLE}</style><a href="/owner/client?id={cid}">К карточке</a>'+result).encode())
                if client and data.get('action')=='advice':
                    try:
                        result=memory_advice.advice(db,cid,data,once=True)
                    except Exception:
                        result='<p>Совет не получен. Проверьте согласие, выбранные источники, отсутствие контактов, актуальность формы и доступ к модели. Повторный запрос может быть платным.</p>'
                    return h.reply((f'<meta charset=utf-8><style>{STYLE}</style><a href="/owner/client?id={cid}#memory">К памяти проекта</a><h1>Проверки для специалиста</h1>'+result).encode())
                if client and data.get('action') in ('approve_rec','start_rec','check_rec'):
                    advice_followup.update(db,cid,data,today)
                    fragment='#rec'+str(int(data['rec']))
                elif client and data.get('action') in ('capture','move','archive','restore','share','unshare'):
                    memory.update(db,cid,data)
                    fragment='#memory'
                elif client:
                    save(weeks,tests,client,data,today)
                else:
                    cid=create(db,data)
            except (ValueError,KeyError,OSError,OverflowError,history.ReportUnavailable):
                return h.reply('<meta charset=utf-8>Запись не сохранена. Проверьте поля, даты, дубликат недели и доступность отчёта для указанного логина. Вернитесь назад для исправления.'.encode(),400)
            h.send_response(303)
            h.send_header('Location',f'/owner/client?id={cid}{fragment}')
            return h.end_headers()
        out=[f'<meta charset=utf-8><meta name="viewport" content="width=device-width,initial-scale=1"><style>{STYLE}',
             'label,summary{display:block;margin:12px 0}summary{cursor:pointer;color:#614182}textarea,input:not([type=checkbox]){width:100%;padding:8px;box-sizing:border-box;font:inherit}main{overflow-wrap:anywhere}</style>',
             '<a href="/owner/center">Центр управления</a> <a href="/owner/client">Все клиенты</a>']
        if client:
            memory.sync(db,weeks,tests,cid,client,today)
            out.append('<a href="#memory">Память PARA</a>')
            out.append(connections(root,client))
            out.append(card(weeks,tests,client,today))
            out.append(memory.panel(db,cid,today))
            out.append(advice_followup.panel(db,cid,today))
            out.append(memory_advice.panel(db,cid))
        else:
            out.append('<h1>Клиенты</h1><main><form method=post><h2>Добавить кампанию</h2>Повторный ввод логина и номера откроет существующую карточку. Не указывайте пароли и контакты.')
            for k,label,n in [('name','Проект',50),('login','Логин кабинета Директа',37),('campaign','Номер кампании',16),('goal','Цель и критерий успеха',300)]:
                out.append(f'<label>{label}<input name={k} maxlength={n} required></label>')
            out.append('<button>Открыть карточку</button></form></main>')
            for key,name,login,campaign in db.execute('SELECT id,name,login,campaign FROM clients ORDER BY name'):
                out.append(f'<p><a href="/owner/client?id={key}">{escape(name)} · {escape(login)} · №{campaign}</a></p>')
        h.reply(''.join(out).encode())
