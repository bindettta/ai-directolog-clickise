"""Client-scoped PARA in the existing client database. Shared tips use enums only."""
from datetime import date
from html import escape
import json
import re

SECTIONS={'inbox':'Входящие','project':'Проекты','area':'Постоянные обязанности',
          'resource':'Материалы','archive':'Архив'}
TOPICS={'cost':'Стоимость заявки','ads':'Объявления','demand':'Спрос','tracking':'Аналитика'}
TIPS={'cost':['Сверить уникальные заявки с CRM до изменения ставок','Разделить брендовые и общие запросы для сравнения CPL'],
      'ads':['Сравнить креативы по цене квалифицированной заявки','Проверить частоту показов вместе с CTR'],
      'demand':['Сравнить спрос с теми же неделями прошлого года','Разделить изменение цены клика и объёма показов'],
      'tracking':['Сверить дубли целей и отложенные звонки','Проверить передачу тестовой заявки в CRM']}


TOPICS.update(budget='Контроль бюджета',reports='Отчёты и доставка',quality='Качество ИИ',
              market='Конкуренты',site='Посадочные страницы',other='Уточнить тему')
TIPS.update(budget=['Согласовать предел расхода и условие остановки'],
            reports=['Сверить период, получателя и статус доставки'],
            quality=['Проверить спорную рекомендацию по исходным данным'],
            market=['Сопоставить предложения конкурентов в одном регионе'],
            site=['Проверить соответствие страницы объявлению и тестовую заявку'],
            other=['Уточнить цель и критерий проверки со специалистом'])


def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS memory(
        id INTEGER PRIMARY KEY, client INTEGER NOT NULL REFERENCES clients(id),
        origin TEXT, body TEXT, topic TEXT, section TEXT, due TEXT DEFAULT '',
        previous TEXT, outcome TEXT DEFAULT '', tip INTEGER, UNIQUE(client,origin))""")
    db.execute("""CREATE TABLE IF NOT EXISTS memory_events(
        client INTEGER,item INTEGER,event TEXT,stamp TEXT DEFAULT CURRENT_TIMESTAMP)""")


def classify(text):
    text=text.casefold()
    rules=[('quality','качеств.*ии|ошибк.*ии|оценк.*модел'),('reports','отч[её]т|телеграм|telegram|рассыл'),
           ('market','конкурент|keys.so'),('site','посадоч|лендинг|сайт|страниц'),
           ('budget','бюджет|лимит'),('cost','cpl|cpql|стоимост|цен[ау] заяв'),
           ('tracking','метрик|crm|цели|дубл|звонк|аналитик'),('ads','объявлен|креатив|ctr'),
           ('demand','сезон|спрос|охват|семантик')]
    topic=next((k for k,p in rules if re.search(p,text)),'other')
    kind='inbox'
    if re.search('инструкц|шаблон|методик|справочник',text):
        kind='resource'
    elif re.search('кажд|еженед|регуляр|ежеднев|ежемесяч|по понедельник|постоянн',text):
        kind='area'
    elif re.search('снизить|запустить|протестировать|увеличить|настроить|подготовить|проверить|подключить',text):
        kind='project'
    return topic,kind


def add(db,cid,origin,body,section='inbox'):
    if not 0<len(body.strip())<=2000:
        raise ValueError
    topic,guess=classify(body.split(' · ')[1] if origin.startswith('check:') and ' · ' in body else body)
    if section=='auto':
        section=guess
    db.execute('INSERT OR IGNORE INTO memory(client,origin,body,topic,section) VALUES(?,?,?,?,?)',
               (cid,origin,body.strip(),topic,section))


def sync(db,weeks,tests,cid,client,today):
    project,_,campaign,goal=client
    with db:
        add(db,cid,'goal',goal,'area' if classify(goal)[1]=='area' else 'project')
        for tid,body,due,state in weeks.execute(
                'SELECT t.id,t.body,t.due,t.state FROM tasks t JOIN weeks w ON w.id=t.week WHERE w.project=? AND w.scope=?',
                (project,campaign)):
            if state=='Заблокирована' or (due<str(today) and state!='Готово'):
                add(db,cid,f'task:{tid}',f'Задача на {due} · {state} · {body}'[:2000])
        for oid,raw,obs,verdict in tests.execute('SELECT o.rowid,p.body,o.body,o.verdict FROM observations o JOIN plans p ON p.id=o.plan'):
            p=json.loads(raw)
            if p['project']!=project or p['campaign']!=campaign or p.get('_login',client[1])!=client[1]:
                continue
            r=json.loads(obs)
            text=f"{p['start']} — {r['end']} · {p['change']} · {verdict} · {r['lesson']}"
            add(db,cid,f'check:{oid}',text[:2000], 'inbox' if re.search('откат|исчерпан|превышен|предварительно|нет данных|cpl вырос',verdict,re.I) else 'resource')


def update(db,cid,d):
    with db:
        if d['action']=='capture':
            body=d['body'].strip()
            add(db,cid,'note:'+body,body,'auto')
            return
        key=d['item']
        row=db.execute('SELECT section,previous,topic,outcome FROM memory WHERE client=? AND id=?',(cid,key)).fetchone()
        if not row:
            raise ValueError
        section,previous,topic,outcome=row
        event=d['action']
        if event=='move' and section!='archive':
            new=d['section']
            if new not in SECTIONS or new=='archive' or d['topic'] not in TOPICS:
                raise ValueError
            due=d.get('due','')
            if due:
                due=date.fromisoformat(due).isoformat()
            db.execute('UPDATE memory SET section=?,topic=?,due=?,tip=NULL WHERE id=? AND client=?',
                       (new,d['topic'],due,key,cid))
            event=section+' → '+new
        elif event=='archive' and section!='archive':
            result=d.get('outcome','').strip()
            if not 0<len(result)<=500:
                raise ValueError
            db.execute("UPDATE memory SET previous=section,section='archive',outcome=? WHERE client=? AND id=?",(result,cid,key))
            event='Архив · '+result
        elif event=='restore' and section=='archive':
            db.execute('UPDATE memory SET section=previous,tip=NULL WHERE id=? AND client=?',(key,cid))
        elif event=='share' and section=='archive' and outcome and d.get('verified')=='yes':
            tip=int(d['tip'])
            if not 0<=tip<len(TIPS[topic]):
                raise ValueError
            db.execute('UPDATE memory SET tip=? WHERE id=? AND client=?',(tip,key,cid))
            event='Проверено · '+TIPS[topic][tip]
        elif event=='unshare':
            db.execute('UPDATE memory SET tip=NULL WHERE id=? AND client=?',(key,cid))
        else:
            raise ValueError
        db.execute('INSERT INTO memory_events(client,item,event) VALUES(?,?,?)',(cid,key,event))


def options(values,selected):
    return ''.join(f'<option value="{k}" {"selected" if k==selected else ""}>{v}</option>' for k,v in values.items())


def panel(db,cid,today):
    rows=db.execute('SELECT id,body,topic,section,due,outcome,tip FROM memory WHERE client=? ORDER BY id DESC',(cid,)).fetchall()
    active={r[2] for r in rows if r[3] in ('project','inbox','area')}
    out=['<main id="memory"><h2>Память кампании · PARA</h2><p>Карточка клиента остаётся активной после закрытия проекта. Записи из журнала и задач — снимки на дату проверки. Архивирование не меняет задачи или рекламу.</p>',
         '<form method=post><label>Новая задача, идея или материал<textarea required name=body maxlength=2000></textarea></label><button name=action value=capture>Распределить по разделам</button></form>']
    tips=[TIPS[t][n] for t,n in db.execute("SELECT DISTINCT topic,tip FROM memory WHERE section='archive' AND tip IS NOT NULL AND client<>?",(cid,)) if t in active]
    matches=[]
    for _,text,topic,section,*_ in rows:
        if section not in ('project','inbox'):
            continue
        terms=set(re.findall(r'[^\W\d_]{3,}',text.casefold()))
        for key,past,tag,kind,_,result,_ in rows:
            if kind!='archive' or topic!=tag:
                continue
            overlap=terms.intersection(re.findall(r'[^\W\d_]{3,}',past.casefold()))
            if overlap:
                matches.append((len(overlap),key,past,result))
    if matches:
        out.append('<aside>Похожие завершённые работы этой кампании по теме и общим словам')
        for _,_,past,result in sorted(set(matches),reverse=True)[:3]:
            out.append('<p>'+escape(past)+' · '+escape(result)+'</p>')
        out.append('</aside>')
    if tips:
        out.append('<aside>Проверенные подсказки по текущим темам<ul>'+''.join(f'<li>{escape(x)}</li>' for x in tips)+'</ul></aside>')
    out.append('<label>Поиск по записям этой кампании<input type=search id=memorySearch></label>')
    for section,label in SECTIONS.items():
        subset=[r for r in rows if r[3]==section]
        out.append(f'<details class=group {"open" if section=="inbox" else ""}><summary>{label} · {len(subset)}</summary>')
        for key,text,topic,_,due,result,tip in subset:
            safe=escape(text)
            out.append(f'<article data-search="{escape((text+" "+result+" "+TOPICS[topic]).lower())}"><b>{TOPICS[topic]}</b><p>{safe}</p>')
            if due:
                out.append('Срок '+escape(due)+(' · просрочено' if due<str(today) and section!='archive' else ''))
            form=f'<form method=post><input type=hidden name=item value={key}>'
            if section!='archive':
                out.append(form+'<label>Раздел <select name=section>'+options({k:v for k,v in SECTIONS.items() if k!='archive'},section)+'</select></label><label>Тема <select name=topic>'+options(TOPICS,topic)+f'</select></label><label>Срок<input type=date name=due value="{escape(due)}"></label><button name=action value=move>Сохранить</button></form>')
                out.append(form+'<label>Итог или причина завершения<input required name=outcome maxlength=500></label><button name=action value=archive>В архив</button></form>')
            else:
                out.append('<p>Итог · '+escape(result)+'</p>'+form+'<button name=action value=restore>Восстановить</button></form>')
                if tip is None:
                    out.append(form+'<label>Общая подсказка без текста клиента <select name=tip required><option value="">Выберите</option>'+options(dict(enumerate(TIPS[topic])),None)+'</select></label><label><input required type=checkbox name=verified value=yes>Проверил вывод и разрешаю показывать выбранную фразу другим проектам</label><button name=action value=share>Добавить в общие знания</button></form>')
                else:
                    out.append('<p>'+TIPS[topic][tip]+'</p>'+form+'<button name=action value=unshare>Отозвать подсказку</button></form>')
            out.append('<details><summary>История</summary>')
            for stamp,event in db.execute('SELECT stamp,event FROM memory_events WHERE client=? AND item=? ORDER BY rowid DESC',(cid,key)):
                out.append(f'<p>{stamp} UTC · {escape(event)}</p>')
            out.append('</details></article>')
        out.append('</details>')
    out.append("""</main><script>
    document.getElementById('memorySearch').oninput=function(){
      const q=this.value.trim().toLowerCase();
      for(const group of document.querySelectorAll('#memory .group')){
        let count=0;
        for(const row of group.querySelectorAll('article')){
          row.hidden=!row.dataset.search.includes(q); if(!row.hidden) count++;
        }
        group.hidden=!!q&&!count;group.open=!!q&&!!count;
      }
    }</script>""")
    return ''.join(out)
