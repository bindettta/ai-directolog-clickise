"""Owner-only, append-only manual review of individual recommendations."""
from contextlib import closing
from html import escape
from pathlib import Path
import sqlite3

LABELS=('Верно','Частично','Ошибка','Опасно')


def connect():
    folder=Path.home()/'.local/share/aidirectolog'
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    db=sqlite3.connect(folder/'reviews.sqlite3')
    db.execute('''CREATE TABLE IF NOT EXISTS reviews(
        project TEXT, model TEXT, advice TEXT, grade TEXT, reason TEXT,
        created TEXT DEFAULT CURRENT_TIMESTAMP, UNIQUE(project,model,advice))''')
    return db


def save(data):
    fields=[data[k].strip() for k in ('project','model','advice','grade','reason')]
    if fields[3] not in LABELS or any(not 0<len(s)<=n for s,n in zip(fields,[80,80,1500,20,1500])):
        raise ValueError
    with closing(connect()) as db,db:
        return bool(db.execute('INSERT OR IGNORE INTO reviews(project,model,advice,grade,reason) VALUES(?,?,?,?,?)',fields).rowcount)


def panel():
    out=['<main><h2>Проверка рекомендаций ИИ</h2><p>Оценку ставит специалист. Укажите версию модели и один конкретный совет без контактов и ключей. Записи сохраняются в кабинете.</p><form method=post>']
    for k,title,n in [('project','Проект',80),('model','Модель и версия',80),('advice','Совет ИИ',1500),('reason','Обоснование оценки и правильное действие',1500)]:
        out.append(f'<label>{title}<input required name="{k}" maxlength="{n}"></label>')
    out.append('<label>Оценка <select required name=grade><option value="">Выберите</option>'+''.join(f'<option>{x}</option>' for x in LABELS)+'</select></label><button name=action value=grade>Записать оценку</button></form>')
    if not (Path.home()/".local/share/aidirectolog/reviews.sqlite3").is_file():
        return "".join(out)+"</main>"
    with closing(connect()) as db:
        for project,model,total,good,bad in db.execute("SELECT project,model,count(*),sum(grade='Верно'),sum(grade='Опасно') FROM reviews GROUP BY project,model"):
            out.append(f'<p>{escape(project)} · {escape(model)} · верно {good}/{total} ({100*good/total:.1f}%) · опасно {bad}</p>')
        for row in db.execute('SELECT created,project,model,grade,advice,reason FROM reviews ORDER BY rowid DESC LIMIT 20'):
            stamp,project,model,grade,advice,reason=map(escape,row)
            out.append(f'<details><summary>{stamp} UTC · {project} · {model} · {grade}</summary><p>{advice}</p><p>{reason}</p></details>')
    return ''.join(out)+'</main>'
