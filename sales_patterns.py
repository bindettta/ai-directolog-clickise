"""Descriptive evidence from labelled transfers; no advertising API access."""
from collections import defaultdict
from datetime import date
from html import escape
import json
import re
from statistics import median

CHANNELS=('Поиск','РСЯ','Ретаргетинг','Карты')


def setup(db):
    db.execute('CREATE TABLE IF NOT EXISTS project_niche(project TEXT PRIMARY KEY, niche TEXT NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS directions(project TEXT,campaign TEXT,channel TEXT,PRIMARY KEY(project,campaign))')
    db.execute('CREATE INDEX IF NOT EXISTS sales_period ON reports(project,start,end)')


def label(db,project,form):
    niche=' '.join(form.get('niche','').casefold().split())
    channel=form.get('channel','')
    if niche:
        if not re.fullmatch(r'[\w .-]{1,60}',niche):
            raise ValueError('Проверьте название ниши.')
        db.execute('INSERT OR IGNORE INTO project_niche VALUES(?,?)',(project,niche))
        if db.execute('SELECT niche FROM project_niche WHERE project=?',(project,)).fetchone()[0]!=niche:
            raise ValueError('У проекта уже указана другая ниша. Проверьте проект.')
    if channel:
        if channel not in CHANNELS:
            raise ValueError('Неизвестный канал.')
        key=(project,form['campaign'].strip())
        db.execute('INSERT OR IGNORE INTO directions VALUES(?,?,?)',(*key,channel))
        if db.execute('SELECT channel FROM directions WHERE project=? AND campaign=?',key).fetchone()[0]!=channel:
            raise ValueError('У кампании уже указан другой канал. Проверьте название.')


def fields(form):
    options=''.join(f'<option {"selected" if form.get("channel")==c else ""}>{c}</option>' for c in CHANNELS)
    return (f'<label>Ниша проекта <input name="niche" maxlength="60" placeholder="Например, аренда бань" value="{escape(form.get("niche",""))}"></label>'
            f'<label>Канал кампании <select name="channel"><option value="">Не указывать</option>{options}</select></label>'
            '<small>Укажите один раз. Ниша и каналы применяются ко всей истории проекта. Для смешанных кампаний оставьте канал пустым.</small>')


def patterns(db,project,start,end,pair,outcome):
    info=db.execute('SELECT niche FROM project_niche WHERE project=?',(project,)).fetchone()
    if not info:
        return '<p>Для сравнения по нише укажите её и каналы в отчётах.</p>'
    niche=info[0]
    channels=dict(db.execute('SELECT campaign,channel FROM directions WHERE project=?',(project,)))
    focus=tuple(channels.get(k) for k in pair)
    rows=db.execute("""SELECT t.*,a.channel AS src,b.channel AS dst FROM transfers t
        JOIN project_niche n ON t.project=n.project
        JOIN directions a ON t.project=a.project AND t.source=a.campaign
        JOIN directions b ON t.project=b.project AND t.target=b.campaign
        WHERE n.niche=? AND t.state='applied' AND t.until<=? AND a.channel<>b.channel
        ORDER BY t.until DESC,t.id DESC""",(niche,end.isoformat()))
    groups=defaultdict(list)
    excluded=0
    for row in rows:
        if date.fromisoformat(row['end'])-date.fromisoformat(row['start'])!=end-start:
            continue
        _,delta=outcome(db,row)
        if delta is None:
            excluded+=1
            continue
        spent=sum(v['spent'] for v,_ in json.loads(row['baseline']))
        if spent>0:
            groups[row['src'],row['dst']].append((row['project'],1000*delta/spent))
    days=(end-start).days+1
    parts=[f'<h2>Опыт по нише «{escape(niche)}»</h2><p>Период сравнения — {days} дн. Изменение остатка на 1 000 ₽ расходов пары. Исключено несопоставимых или незакрытых переносов — {excluded}.</p>']
    if not groups:
        parts.append('<p>Нет оценённых переносов между разными каналами за такой срок.</p>')
    for key,items in sorted(groups.items(),key=lambda g:g[0]!=focus):
        values=[x for _,x in items]
        count=len(items)
        projects=len(set(p for p,_ in items))
        wins=sum(x>0 for x in values)
        losses=sum(x<0 for x in values)
        mid=median(values)
        advice='Мало наблюдений. Не делать вывод о направлении.'
        if count>=5 and projects>=2:
            if losses/count>=.7 and mid<0:
                advice='Чаще наблюдалось ухудшение. Перед повтором проверьте спрос и лимит потерь.'
            elif wins/count>=.7 and mid>0:
                advice='Чаще наблюдалось улучшение. Рассмотрите отдельный тест с контролем.'
            else:
                advice='Результаты неоднозначны. Не увеличивайте шаг по этой истории.'
        mark=' · выбранное направление' if key==focus else ''
        parts.append(f'<p><b>{escape(key[0])} → {escape(key[1])}{mark}</b><br>Переносов — {count}, проектов — {projects}. Улучшений — {wins}, ухудшений — {losses}, без изменений — {count-wins-losses}. Медиана {mid:+.2f} ₽. {advice}</p>')
    parts.append('<small>Ориентир — от 5 переносов в 2 проектах и от 70% исходов в одну сторону. Наблюдения могут зависеть друг от друга. Причинность и статистическая значимость не установлены.</small>')
    return ''.join(parts)
