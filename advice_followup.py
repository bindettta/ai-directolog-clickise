"""Campaign-specific decisions in the existing clients database."""
from datetime import date, timedelta
from html import escape
import campaign_memory

DAYS=(3,7,14)
OUTCOMES={'yes':'подтверждена','no':'не подтвердилась','wait':'недостаточно данных'}

def init(db):
    db.execute('CREATE TABLE IF NOT EXISTS recommendations(id INTEGER PRIMARY KEY, client INTEGER, source TEXT, body TEXT, created TEXT, decision TEXT, approved TEXT, started TEXT, UNIQUE(client,source))')
    db.execute('CREATE TABLE IF NOT EXISTS milestones(rec INTEGER, day INTEGER, checked TEXT, verdict TEXT, note TEXT, PRIMARY KEY(rec,day))')

def remember(db,cid,source,body,today):
    db.execute('INSERT OR IGNORE INTO recommendations(client,source,body,created) VALUES(?,?,?,?)',
               (cid,source,body,str(today)))

def due(start,day):
    return date.fromisoformat(start)+timedelta(days=day+1)

def update(db,cid,d,today):
    key=int(d['rec'])
    action=d['action']
    with db:
        row=db.execute('SELECT created,decision,approved,started FROM recommendations WHERE id=? AND client=?',(key,cid)).fetchone()
        if not row:
            raise ValueError
        created,decision,approved,start=row
        note=d.get('note','').strip()
        if action=='approve_rec' and not decision and 0<len(note)<=500:
            if db.execute('UPDATE recommendations SET decision=?,approved=? WHERE id=? AND decision IS NULL',(note,str(today),key)).rowcount:
                return
        if action=='start_rec' and approved and not start:
            actual=date.fromisoformat(d['started'])
            if date.fromisoformat(approved)<=actual<=today and db.execute('UPDATE recommendations SET started=? WHERE id=? AND started IS NULL',(str(actual),key)).rowcount:
                return
        if action=='check_rec' and start and 0<len(note)<=500:
            day=int(d['day'])
            verdict=d['verdict']
            if day in DAYS and verdict in OUTCOMES and due(start,day)<=today:
                if db.execute('INSERT OR IGNORE INTO milestones VALUES(?,?,?,?,?)',(key,day,str(today),verdict,note)).rowcount:
                    campaign_memory.add(db,cid,f'follow:{key}:{day}:{verdict}',
                        f'{decision} · {day} дн. · {today} · гипотеза {OUTCOMES[verdict]} · {note}','resource')
                    return
        raise ValueError

def reminders(read,today):
    if not read('clients',"SELECT name FROM sqlite_master WHERE name='milestones'"):
        return []
    out=[]
    for key,cid,name,campaign,start,done in read('clients','''SELECT r.id,c.id,c.name,c.campaign,r.started,group_concat(m.day)
        FROM recommendations r JOIN clients c ON c.id=r.client LEFT JOIN milestones m ON m.rec=r.id
        WHERE r.started IS NOT NULL GROUP BY r.id ORDER BY r.started'''):
        pending=[str(day) for day in DAYS if due(start,day)<=today and str(day) not in (done or '').split(',')]
        if pending:
            out.append((f'client?id={cid}#rec{key}',f'{name} · №{campaign} · проверить решение {key} за {", ".join(pending)} дн.'))
    return out

def panel(db,cid,today):
    out=['<main id="follow"><h2>Проверка рекомендаций</h2>Записи не меняют рекламу. День внедрения исключён. Проверка доступна после окончания последнего дня периода.']
    for key,body,created,decision,approved,start in db.execute('SELECT id,body,created,decision,approved,started FROM recommendations WHERE client=? ORDER BY id DESC',(cid,)):
        out.append(f'<article id="rec{key}"><h3>№{key} · {created}</h3><div style="white-space:pre-wrap">{escape(body)}</div>')
        form=f'<form method=post><input type=hidden name=rec value="{key}">'
        note='<textarea name=note required maxlength=500></textarea>'
        if not decision:
            out.append(form+'Изменение и критерий успеха'+note+'<button name=action value=approve_rec>Согласовать</button></form>')
        else:
            out.append(f'<p>Согласовано {approved} · {escape(decision)}</p>')
            if not start:
                out.append(form+f'Дата внедрения<input type=date required name=started min="{approved}" max="{today}"><button name=action value=start_rec>Внедрено</button></form>')
            else:
                out.append(f'<p>Внедрено {start}</p>')
                for day in DAYS:
                    when=due(start,day)
                    out.append(f'<p>{day} дн. · {when}</p>')
                    row=db.execute('SELECT checked,verdict,note FROM milestones WHERE rec=? AND day=?',(key,day)).fetchone()
                    if row:
                        out.append(f'{row[0]} · {OUTCOMES[row[1]]} · {escape(row[2])}')
                    elif when<=today:
                        out.append(form+f'<input type=hidden name=day value={day}><button name=action value=compare_rec>Сравнить закрытые периоды через Директ и Метрику</button></form>')
                        opts=''.join(f'<option value="{k}">{v}</option>' for k,v in OUTCOMES.items())
                        out.append(form+f'<input type=hidden name=day value={day}>Гипотеза <select required name=verdict><option value="">Выберите итог</option>{opts}</select><label>Показатели до и после, вывод{note}</label><button name=action value=check_rec>Записать результат</button></form>')
        out.append('</article>')
    return ''.join(out)+'</main>'
