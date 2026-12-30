"""Owner-only pairing for dedicated report bots. No polling of shared bots."""
import json
import re
import secrets
import sqlite3
import time
from contextlib import closing
from html import escape
from pathlib import Path
from urllib.parse import parse_qsl
from urllib.request import Request, build_opener
from performance import NoRedirect


def database():
    folder = Path.home()/'.local/share/aidirectolog'
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    db = sqlite3.connect(folder/'telegram.sqlite3')
    db.row_factory = sqlite3.Row
    db.execute('CREATE TABLE IF NOT EXISTS pairing(login TEXT PRIMARY KEY, bot TEXT, nonce TEXT, expires INTEGER, phase TEXT, chat TEXT, title TEXT, pin TEXT, periods TEXT)')
    return db


def token(login):
    if not re.fullmatch('[a-zA-Z0-9._-]{1,80}',login):
        raise ValueError
    path = Path.home()/'.secrets'/('report-bot-'+login)
    if path.is_symlink() or path.stat().st_mode & 0o077:
        raise ValueError
    value = path.read_text().strip()
    if not re.fullmatch('[0-9]+:[a-zA-Z0-9_-]+',value):
        raise ValueError
    return value


def destination(login):
    with closing(database()) as db:
        row = db.execute("SELECT * FROM pairing WHERE login=? AND phase='ready'",(login,)).fetchone()
        key = token(login)
        if not row or key.split(':')[0]!=row['bot'].split(':')[0]:
            raise ValueError
        return key,row['chat'],row['periods']


def api(key,method,**params):
    req = Request('https://api.telegram.org/bot'+key+'/'+method,
                  data=json.dumps(params).encode(),headers={'Content-Type':'application/json'})
    with build_opener(NoRedirect).open(req,timeout=8) as response:
        payload = json.load(response)
    if payload.get('ok') is not True:
        raise ValueError
    return payload['result']


class Notice(Exception):
    pass


def step(db,login,action,data):
    row = db.execute('SELECT * FROM pairing WHERE login=?',(login,)).fetchone()
    if action=='reset':
        db.execute("UPDATE pairing SET phase='off',chat='',title='',pin='',nonce='' WHERE login=? AND nonce=?",(login,data['nonce']))
        return
    key = token(login)
    if action=='start' and (not row or row['phase']=='off' or
                            (row['phase']!='ready' and row['expires']<time.time())):
        bot = api(key,'getMe')
        if not bot['is_bot'] or str(bot['id'])!=key.split(':')[0]:
            raise ValueError
        if api(key,'getWebhookInfo')['url']:
            raise Notice('У бота уже настроен webhook. Используйте отдельного бота для отчётов.')
        periods = ','.join(k for k in ('day','week','month') if data.get(k)=='yes')
        if not periods:
            raise Notice('Выберите хотя бы один период.')
        db.execute('INSERT OR REPLACE INTO pairing VALUES (?,?,?,?,?,?,?,?,?)',
                   (login,str(bot['id'])+':'+bot['username'],secrets.token_hex(8),int(time.time())+900,'wait','','','',periods))
        return
    if not row or row['nonce']!=data['nonce'] or row['expires']<time.time() or row['bot'].split(':')[0]!=key.split(':')[0]:
        raise Notice('Обновите страницу. Код действует 15 минут.')
    if action=='find' and row['phase']=='wait':
        messages = api(key,'getUpdates',timeout=0,limit=100)
        matches = {}
        for update in messages:
            msg = update.get('message',{})
            chat = msg.get('chat',{})
            if chat.get('type') not in ('private','group','supergroup'):
                continue
            command = '/start' if chat['type']=='private' else '/start@'+row['bot'].split(':')[1]
            if msg.get('text','').strip()==command+' '+row['nonce']:
                matches[str(chat['id'])] = chat.get('title') or chat.get('first_name') or 'Личный чат'
        if len(matches)!=1:
            raise Notice('Нужен один чат с кодом. Сверьте команду, имя бота и убедитесь, что другой сервис не забирает сообщения.')
        chat,title = next(iter(matches.items()))
        db.execute("UPDATE pairing SET chat=?,title=?,phase='found' WHERE login=? AND nonce=? AND phase='wait'",(chat,title,login,row['nonce']))
        return
    if action=='test' and row['phase']=='found':
        from daily_monitor import telegram
        pin = secrets.token_hex(4)
        if not db.execute("UPDATE pairing SET phase='uncertain',pin=? WHERE login=? AND nonce=? AND phase='found'",(pin,login,row['nonce'])).rowcount:
            raise ValueError
        db.commit()
        telegram(key,row['chat'],'Проверка доставки отчётов. Передайте специалисту код подключения '+pin+'. Рекламных данных в сообщении нет.')
        db.execute("UPDATE pairing SET phase='sent' WHERE login=? AND nonce=?",(login,row['nonce']))
        return
    if action=='confirm' and row['phase'] in ('sent','uncertain'):
        if not secrets.compare_digest(row['pin'],data.get('pin','').strip()):
            raise Notice('Код не совпадает. Уточните его у получателя.')
        db.execute("UPDATE pairing SET phase='ready',pin='' WHERE login=? AND nonce=?",(login,row['nonce']))
        return
    raise Notice('Шаг уже выполнен. Обновите страницу.')


def deliveries(login, chat):
    path = Path.home()/'.local/share/aidirectolog/deliveries.sqlite3'
    rows = []
    if path.is_file():
        try:
            with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True)) as db:
                rows = db.execute('SELECT day,status FROM deliveries WHERE login=? AND chat=? ORDER BY rowid DESC LIMIT 5',
                                  (login,chat)).fetchall()
        except sqlite3.Error:
            return '<p>Журнал отправок временно недоступен.</p>'
    if not rows:
        return '<p>Отправок отчётов в этот чат пока нет. Тестовые коды не учитываются.</p>'
    items = []
    for period,status in rows:
        kind,_,end = period.rpartition(':')
        label = {'week':'Неделя','month':'Месяц'}.get(kind,'День')
        outcome = 'Telegram принял отчёт' if status.startswith('sent ') else 'Нет подтверждения. Сверьте переписку перед повтором.'
        items.append(f'<li>{label} по {escape(end)} · {outcome}</li>')
    return '<h3>Последние отправки в этот чат</h3><ul>'+''.join(items)+'</ul>'


def page(db,note=''):
    from owner_dashboard import STYLE
    out = [f'<meta charset=utf-8><meta name="viewport" content="width=device-width,initial-scale=1"><style>{STYLE}code,input{{font:inherit;padding:6px;overflow-wrap:anywhere}}label{{display:block;margin:10px 0}}</style>',
           '<a href="/owner/insights#telegram">← Инструкция</a><h1>Подключение Telegram</h1>',
           '<p>Только для отдельных ботов отчётов. Не подключайте бота, которым уже пользуется другой сервис. Подтверждение чата не запускает расписание.</p>']
    if note:
        out.append('<aside>'+escape(note)+'</aside>')
    profiles = sorted((Path.home()/'.secrets').glob('report-bot-*'))
    if not profiles:
        out.append('<aside>Нет подготовленных ботов. Попросите администратора сохранить токен отдельного бота в закрытом файле ~/.secrets/report-bot-ЛОГИН, где ЛОГИН — логин кабинета Директа. Права файла 600. Не вставляйте токен в чат.</aside>')
    for path in profiles:
        login = path.name[len('report-bot-'):]
        row = db.execute('SELECT * FROM pairing WHERE login=?',(login,)).fetchone()
        phase = row['phase'] if row else 'off'
        out.append(f'<main><h2>{escape(login)}</h2><form method="post"><input type=hidden name=login value="{escape(login)}">')
        if phase=='off' or (phase!='ready' and row['expires']<time.time()):
            out.append('1. Выберите отчёты')
            for k,title in [('day','Каждое утро'),('week','По понедельникам'),('month','Первого числа')]:
                out.append(f'<label><input type=checkbox name={k} value=yes>{title}</label>')
            out.append('<button name=action value=start>Проверить бота и получить код</button>')
        else:
            name = escape(row['bot'].split(':')[1])
            nonce = row['nonce']
            out.append(f'<input type=hidden name=nonce value="{nonce}"><p>Бот @{name} · '+', '.join({'day':'день','week':'неделя','month':'месяц'}[k] for k in row['periods'].split(','))+'</p>')
            if phase=='wait':
                out.append(f'<p>2. Передайте клиенту <a href="https://t.me/{name}?start={nonce}">ссылку на бота</a>. В личном чате нужно нажать «Запустить». Для группы добавьте бота и отправьте туда команду</p><code>/start@{name} {nonce}</code><p>Код действует 15 минут для всех шагов.</p><button name=action value=find>Найти чат</button>')
            else:
                out.append(f'<p>Получатель · {escape(row["title"])} · {escape(row["chat"])}</p>')
                if phase=='found':
                    out.append('3. Сверьте получателя. В чат уйдёт только код.<p><button name=action value=test>Отправить тест в этот чат</button></p>')
                elif phase in ('sent','uncertain'):
                    out.append('4. Сверьте доставку с клиентом. Повторно сообщение не отправляется.<label>Код из тестового сообщения <input name=pin autocomplete=off></label><button name=action value=confirm>Подтвердить</button>')
                else:
                    out.append(deliveries(login,row['chat']))
                    out.append('<aside>Доставка подтверждена. Для запуска администратор должен проверить профиль Директа и включить таймер. Статус таймера здесь не проверяется.</aside>')
            out.append('<p><button name=action value=reset>Отвязать чат и сбросить настройку</button></p>')
        out.append('</form></main>')
    return ''.join(out).encode()


def handle(handler):
    note = ''
    with closing(database()) as db:
        if handler.command=='POST':
            try:
                size = int(handler.headers.get('Content-Length',0))
                if not 0<size<=2048:
                    raise ValueError
                data = dict(parse_qsl(handler.rfile.read(size).decode(),max_num_fields=10))
                with db:
                    step(db,data['login'],data['action'],data)
                handler.send_response(303)
                handler.send_header('Location','/owner/telegram')
                return handler.end_headers()
            except Notice as error:
                note = str(error)
            except Exception:
                note = 'Шаг не подтверждён. Проверьте файл бота и соединение. После отправки теста сначала сверьте чат.'
        handler.send_response(200)
        handler.send_header('Content-Type','text/html; charset=utf-8')
        handler.send_header('Cache-Control','no-store')
        handler.send_header('Content-Security-Policy',"frame-ancestors 'none'; form-action 'self'; base-uri 'none'")
        handler.end_headers()
        handler.wfile.write(page(db,note))
