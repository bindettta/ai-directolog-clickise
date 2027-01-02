"""Private overview of local records. No external requests or writes."""
from collections import defaultdict
from contextlib import closing
from datetime import datetime
from html import escape
import json
from pathlib import Path
import sqlite3
from zoneinfo import ZoneInfo
from decimal import Decimal
from owner_dashboard import STYLE

import center_actions


def page(root=None, today=None, *, digest=False):
    root=root or Path.home()/'.local/share/aidirectolog'
    today=today or datetime.now(ZoneInfo('Europe/Moscow')).date()
    cards=defaultdict(list)
    accounts=defaultdict(list)
    warnings=[]
    urgent=[]
    opened=done=late=correct=total=danger=0

    def read(name,query):
        path=root/(name+'.sqlite3')
        if not path.is_file():
            return []
        try:
            with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=1)) as db:
                if name=='ab' and not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='trials'").fetchone():
                    return []
                return db.execute(query).fetchall()
        except sqlite3.Error:
            warnings.append('Недоступен журнал '+name+'. Итоги неполные.')
            return []

    for project,scope,due,task,state,result in read('weekly',
            'SELECT project,scope,due,t.body,state,result FROM tasks t JOIN weeks w ON w.id=t.week ORDER BY due'):
        closed=state=='Готово'
        overdue=not closed and due<str(today)
        done+=closed
        opened+=not closed
        late+=overdue
        label='Просрочено' if overdue else state
        if not closed and (due<=str(today) or state=='Заблокирована'):
            urgent.append(('week',f'{project} · {scope} · {due} · {label} · {task}'))
        cards[project].append(('week',f'{due} · {scope} · {label} · {task}',result or state))

    for raw,obs,verdict in read('history','''SELECT p.body,o.body,o.verdict FROM plans p
            LEFT JOIN observations o ON o.rowid=(SELECT max(rowid) FROM observations WHERE plan=p.id)
            ORDER BY p.id DESC'''):
        try:
            p=json.loads(raw)
            cost=Decimal(json.loads(obs)['cost']) if obs else None
            limit=Decimal(p['budget'])
            title=f"№{p['campaign']} · {p['start']} · {p['change']}"
            budget=f"Лимит теста {limit:.2f} ₽ · "+(f"расход {cost:.2f} ₽" if cost is not None else 'расход пока неизвестен')
            cards[p['project']].append(('history',title,budget+' · '+(verdict or 'Ожидается проверка')))
            if cost is not None and (cost>=limit or 'откат' in verdict.lower()):
                urgent.insert(0,('history',p['project']+' · '+title+' · '+budget+' · проверить решение'))
        except (ValueError,TypeError,KeyError,ArithmeticError,AttributeError):
            warnings.append('Не удалось прочитать одну запись журнала решений.')

    for project,model,advice,grade,reason in read('reviews',
            'SELECT project,model,advice,grade,reason FROM reviews ORDER BY rowid DESC'):
        total+=1
        correct+=grade=='Верно'
        danger+=grade=='Опасно'
        cards[project].append(('market',model+' · '+grade+' · '+advice,reason))

    for login,phase,periods in read('telegram','SELECT login,phase,periods FROM pairing'):
        status={'ready':'Чат подтверждён','off':'Отключено','uncertain':'Проверить тест вручную'}.get(phase,'Подключение не завершено')
        accounts[login].append(status+' · '+', '.join({'day':'день','week':'неделя','month':'месяц'}.get(k,k) for k in periods.split(',')))
    for login,day,status in read('deliveries','SELECT login,day,status FROM deliveries ORDER BY rowid DESC'):
        if status=='uncertain':
            urgent.append(('telegram',f'{login} · {day} · сверить доставку в чате до повтора'))
        accounts[login].append(day+' · '+('Telegram принял отчёт' if status.startswith('sent ') else 'Нет подтверждения'))
    for path in (Path.home()/'.secrets').glob('report-bot-*'):
        accounts.setdefault(path.name[len('report-bot-'):],[])
    parts=[f'<meta charset=utf-8><meta name="viewport" content="width=device-width,initial-scale=1"><title>Центр управления</title><style>{STYLE}',
           'details{padding:14px;background:white;margin:10px 0;border-radius:14px;overflow-wrap:anywhere}summary{cursor:pointer;font-weight:650}input{width:100%;padding:12px;box-sizing:border-box;font:inherit}li{margin:12px 0}li a{padding:0;text-decoration:underline;color:#51356b}main{overflow-wrap:anywhere}</style>',
           f'<header>AI-директолог · {today:%d.%m.%Y} МСК</header><h1>Центр управления</h1><nav><a href="/owner/morning">Утренняя сводка</a><a href="/owner/sales">Продажи</a><a href="/owner/crm">Подключить CRM</a><a href="/owner/autotarget">Эксперименты и автотаргетинг</a>']
    for path,label in [('creatives','Креативы РСЯ'),('client','Клиенты'),('business','Яндекс Бизнес'),('','Директ'),('week','План недели'),('history','Решения'),('market','Конкуренты и оценки'),('insights#planning','Прогноз'),('insights#report','Отчёты'),('telegram','Telegram')]:
        parts.append(f'<a href="/owner/{path}">{label}</a>')
    parts.append('</nav>')
    for cid,name,login,campaign in read('clients','SELECT id,name,login,campaign FROM clients ORDER BY name'):
        cards[f'{name} · {login}'].append((f'client?id={cid}',f'Открыть карточку · №{campaign}','План, тесты и отчёт'))
    counts,signals=center_actions.collect(read,today,cards,warnings)
    urgent=([x for x in signals if x[1].startswith('Срочно')] + urgent +
            [x for x in signals if not x[1].startswith('Срочно')])
    import advice_followup
    urgent=advice_followup.reminders(read,today)+urgent
    if digest:
        return cards,counts,urgent,warnings,opened,late
    parts.append('<section>')
    for label,value in [('Проекты',len(cards)),('Открыто задач',opened),('Просрочено',late),('Выполнено',done),('Верных советов',f'{correct} из {total}' if total else 'Нет оценок'),('Опасных советов',danger if total else '—')]:
        parts.append(f'<article>{label}<b>{value}</b></article>')
    for key,label in [('pending','Заявки без обработки'),('loss','Кампании в минусе'),('down','Снижение остатка'),('due','Проверить A/B')]:
        parts.append(f'<article>{label}<b>{counts[key]}</b></article>')
    parts.append('</section><small>Последний отчёт каждой кампании. Остаток — маржа после рекламы и возвратов до постоянных расходов. Динамика только по соседним закрытым периодам равной длины. Сроки A/B по отмеченным стартам.</small>')
    parts.extend('<aside>'+escape(x)+'</aside>' for x in warnings)
    parts.append('<h2>Что требует внимания</h2>')
    if urgent:
        parts.append('<main><ol>'+''.join(f'<li><a href="/owner/{link}">{escape(text)}</a></li>' for link,text in urgent)+'</ol></main>')
    else:
        parts.append('<aside>В доступных записях нет срочных задач. Проверьте полноту данных.</aside>')
    parts.append('<h2>Проекты</h2><p>Сводка по сохранённым данным. Записи объединены по точному названию проекта. Бюджеты отдельных тестов могут пересекаться. Данные Директа не обновляются автоматически.</p>')
    if not cards:
        parts.append('<a href="/owner/week">Создать первый план</a>')
    else:
        parts.append('<input type=search placeholder="Найти проект" aria-label="Найти проект" oninput="for(const d of document.querySelectorAll(\'details\'))d.hidden=!d.dataset.name.includes(this.value.toLowerCase().trim())">')
    for project,items in sorted(cards.items()):
        parts.append(f'<details data-name="{escape(project.lower())}"><summary>{escape(project)} · записей {len(items)}</summary><ul>')
        parts.extend(f'<li><a href="/owner/{link}">{escape(title)}</a><small>{escape(note)}</small></li>' for link,title,note in items)
        parts.append('</ul></details>')
    parts.append('<h2>Кабинеты и доставка</h2><small>По логину кабинета. Подтверждение чата не означает, что таймер запущен.</small>')
    for login,items in sorted(accounts.items()):
        parts.append('<main><strong>'+escape(login)+'</strong><p>'+escape(' · '.join(items[:4]) or 'Ожидается подключение')+'</p></main>')
    if not accounts:
        parts.append('<p>Нет записей о подключениях.</p>')
    return ''.join(parts).encode()
