"""Owner-only decisions and follow-up observations. Read-only Direct reports."""
from contextlib import closing
from datetime import date
from decimal import Decimal
from html import escape
import json
from pathlib import Path
import re
import sqlite3
from urllib.parse import parse_qsl
from zoneinfo import ZoneInfo
from datetime import datetime

PLAN = dict(project="Проект", campaign="Номер кампании", change="Что изменили",
            reason="Почему", undo="Как вернуть прежние настройки", start="Первый день после изменения",
            days="Дней в каждом периоде", lag="Дней ожидания отложенных заявок",
            ceiling="Предел CPL, ₽", budget="Лимит расходов теста, ₽",
            cost="Расход до, ₽", leads="Уникальные заявки до")
RESULT = dict(end="Данные по дату включительно", cost="Расход после, ₽",
              leads="Уникальные заявки после", lesson="Вывод или фактическое действие")


def fields(labels, allow_direct=True):
    out = []
    for key, label in labels.items():
        kind = 'type="date"' if key in ('start','end') else 'maxlength="500"'
        if key == 'cost' and allow_direct:
            out.append('<label><input type="checkbox" name="direct" value="yes">Загрузить расход, показы и клики из Директа при сохранении. Только для рублёвого кабинета. Оставьте расход пустым. Период до 365 полных дней, заявки из CRM укажите вручную.</label>')
            out.append(f'<label>{label} (для ручного ввода)<input name="cost"></label>')
            continue
        out.append(f'<label>{label}<input required name="{key}" {kind}></label>')
    return ''.join(out)


def validate(data, labels):
    if data.keys() != labels.keys():
        raise ValueError
    for key, value in data.items():
        if not value.strip() or len(value)>500:
            raise ValueError
        if key in ('start','end'):
            if date.fromisoformat(value) > datetime.now(ZoneInfo('Europe/Moscow')).date():
                raise ValueError
        if key in ('days','lag','leads','campaign'):
            if not re.fullmatch('[0-9]{1,16}', value) or (key in ('days','campaign') and not int(value)):
                raise ValueError
        if key in ('cost','ceiling','budget'):
            if not re.fullmatch(r'[0-9]{1,10}([.,][0-9]{1,2})?', value):
                raise ValueError
            data[key] = value.replace(',', '.')
            if key != 'cost' and not Decimal(data[key]):
                raise ValueError


def assess(plan, result, today):
    start = date.fromisoformat(plan['start'])
    end = date.fromisoformat(result['end'])
    days = (end-start).days+1
    if not 1 <= days <= int(plan['days']):
        raise ValueError
    cost, n = Decimal(result['cost']), int(result['leads'])
    old, m = Decimal(plan['cost']), int(plan['leads'])
    def cpl(total, count):
        return f'{total/count:.2f} ₽' if count else 'нет заявок'
    summary = f'CPL до — {cpl(old,m)}, после — {cpl(cost,n)}. '
    if n and m and old:
        summary += f'Изменение CPL {100*(cost*m/(old*n)-1):+.1f}%. '
    if cost >= Decimal(plan['budget']):
        summary += 'Лимит исчерпан. Не продолжайте расход без согласования. '
    if cost > Decimal(plan['budget']):
        return summary + 'Превышен лимит расходов. Проверьте откат.'
    if days != int(plan['days']) or (today-end).days <= int(plan['lag']):
        return summary + 'Предварительно. Дождитесь полных периодов и учёта отложенных заявок.'
    if not cost and not n:
        return summary + 'Нет данных о расходе и заявках. Проверьте показы и учёт.'
    if not n or cost > Decimal(plan['ceiling'])*n:
        return summary + 'Проверьте CRM, звонки и внешние изменения. Рассмотрите откат.'
    if m and cost*m > old*n:
        return summary + 'В пределах лимита, но CPL вырос. Проверьте качество и объём заявок.'
    return summary + 'CPL в пределах лимита. Сверьте продажи и объём заявок до масштабирования.'


class ReportUnavailable(Exception):
    pass


def import_stats(plan, target, today):
    from datetime import timedelta
    from performance import campaign_stats
    start = date.fromisoformat(plan['start'])
    days = int(plan['days'])
    if days > 365:
        raise ValueError
    if target is plan:
        end = start - timedelta(days=1)
        start -= timedelta(days=days)
    else:
        end = date.fromisoformat(target['end'])
        if end >= today or not 0 <= (end-start).days < days:
            raise ValueError
    folder = Path.home()/'.secrets'
    try:
        login = (folder/'aidirectolog-login').read_text().strip()
        if not re.fullmatch(r'[a-zA-Z0-9._-]{1,80}',login) or plan.get('_login',login) != login:
            raise ReportUnavailable
        token = (folder/'yandex-direct-token').read_text().strip()
        stats = campaign_stats(login,str(start),str(end),token)
        views, clicks, cost = stats[int(plan['campaign'])]
        target['cost'] = format(cost,'.2f')
        target['_login'] = login
        target['_report'] = f'Директ · {start} — {end} · показы {views} · клики {clicks} · расход с НДС'
    except Exception as exc:
        raise ReportUnavailable from exc


def signals(login):
    """Only allowlisted flags from paired Direct reports for the same account."""
    path = Path.home()/'.local/share/aidirectolog/history.sqlite3'
    if not path.is_file():
        return {}
    result = {}
    try:
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True)) as db:
            for body, raw, verdict in db.execute(
                    'SELECT p.body,o.body,o.verdict FROM observations o JOIN plans p ON p.id=o.plan ORDER BY o.rowid DESC'):
                plan, record = json.loads(body), json.loads(raw)
                if plan.get('_login') != login or record.get('_login') != login:
                    continue
                cid = int(plan['campaign'])
                cost = Decimal(record['cost'])
                if cost >= Decimal(plan['budget']):
                    flag = 'лимит расходов исчерпан'
                elif 'Предварительно' in verdict:
                    flag = 'проверка не завершена'
                elif 'Рассмотрите откат' in verdict:
                    flag = 'требовалась проверка отката'
                elif 'CPL вырос' in verdict:
                    flag = 'стоимость заявки выросла'
                else:
                    flag = 'нет подтверждённого вывода о росте продаж'
                result.setdefault(cid,flag)
    except (sqlite3.Error, ValueError, KeyError, TypeError):
        return {}
    return result


def save(db, data, today):
    key = data.pop('id', '')
    direct = data.pop('direct', '') == 'yes'
    if direct:
        if data.get('cost'):
            raise ValueError
        data['cost'] = '0'
    if not key:
        validate(data, PLAN)
        if direct:
            import_stats(data,data,today)
        db.execute('INSERT OR IGNORE INTO plans(body) VALUES (?)', (json.dumps(data, sort_keys=True),))
        return
    row = db.execute('SELECT body FROM plans WHERE id=?', (key,)).fetchone()
    if not row:
        raise ValueError
    validate(data, RESULT)
    plan = json.loads(row[0])
    if direct:
        if '_login' not in plan:
            raise ValueError
        import_stats(plan,data,today)
    verdict = assess(plan, data, today)
    if "откат" in verdict:
        verdict += " После согласования сверьте текущие настройки с изменением, затем выполните план вручную — " + json.loads(row[0])["undo"] + ". Зафиксируйте результат отдельной проверкой."
    db.execute('INSERT OR IGNORE INTO observations(plan,body,verdict) VALUES (?,?,?)',
               (key,json.dumps(data, sort_keys=True),verdict))


def page(db):
    from owner_dashboard import STYLE
    html = [f'<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style>{STYLE}',
            'input{display:block;width:100%;padding:8px;box-sizing:border-box}label{display:block;margin:10px 0}main{overflow-wrap:anywhere}</style>',
            '<a href="/owner/">Кабинет</a><h1>Журнал решений</h1>',
            '<p>Записывайте одно изменение за раз. Берите одинаковую длительность до и после, один источник заявок и одинаковую атрибуцию. Без персональных данных и ключей. Директ не изменяется.</p>',
            '<details><summary>Записать изменение</summary><form method="post">',
            fields(PLAN),'<button>Сохранить</button></form></details>']
    for key, body in db.execute('SELECT id,body FROM plans ORDER BY id DESC'):
        p = json.loads(body)
        html.append(f'<main><h2>{escape(p["project"])} · № {escape(p["campaign"])}</h2>')
        if '_report' in p:
            html.append(escape(p['_report']))
        html.extend(f'<p>{label} — {escape(p[k])}</p>' for k,label in PLAN.items() if k not in ('project','campaign'))
        for raw, verdict, stamp in db.execute('SELECT body,verdict,stamp FROM observations WHERE plan=? ORDER BY rowid DESC',(key,)):
            r = json.loads(raw)
            if '_report' in r:
                html.append(escape(r['_report']))
            html.append(f'<aside>{stamp} UTC · по {escape(r["end"])} · {escape(r["cost"])} ₽ · заявок {escape(r["leads"])}<p>{escape(verdict)}</p>{escape(r["lesson"])}</aside>')
        html.append(f'<details><summary>Добавить проверку</summary><form method="post"><input type="hidden" name="id" value="{key}">'+fields(RESULT, '_login' in p)+'<button>Сравнить и сохранить</button></form></details></main>')
    return ''.join(html).encode()


def init(db):
    db.execute('CREATE TABLE IF NOT EXISTS plans(id INTEGER PRIMARY KEY, body TEXT UNIQUE)')
    db.execute('CREATE TABLE IF NOT EXISTS observations(plan INTEGER, body TEXT, verdict TEXT, stamp TEXT DEFAULT CURRENT_TIMESTAMP, UNIQUE(plan,body))')


def handle(handler):
    try:
        folder = Path.home()/'.local/share/aidirectolog'
        folder.mkdir(mode=0o700,parents=True,exist_ok=True)
        with closing(sqlite3.connect(folder/'history.sqlite3')) as db, db:
            init(db)
            if handler.command == 'POST':
                size = int(handler.headers.get('Content-Length',0))
                if not 0 < size <= 32768:
                    raise ValueError
                pairs = parse_qsl(handler.rfile.read(size).decode(),strict_parsing=True,max_num_fields=16)
                if len(dict(pairs)) != len(pairs):
                    raise ValueError
                save(db,dict(pairs),datetime.now(ZoneInfo('Europe/Moscow')).date())
                db.commit()
                handler.send_response(303)
                handler.send_header('Location','/owner/history')
                return handler.end_headers()
            return handler.reply(page(db))
    except ReportUnavailable:
        return handler.reply('<meta charset=utf-8>Расход не сохранён. Проверьте кабинет и номер кампании. Если отчёт формируется, повторите позже.'.encode(),503)
    except (ValueError, OverflowError):
        return handler.reply('<meta charset=utf-8>Проверьте поля, суммы и даты. При импорте оставьте расход пустым и выберите только завершённые дни. Дата проверки должна попадать в период теста.'.encode(),400)
    except (OSError, sqlite3.Error):
        return handler.reply('<meta charset=utf-8>Журнал недоступен. Проверьте доступ к хранилищу.'.encode(),503)
