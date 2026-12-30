"""One scheduled run per client. Preview by default, no campaign writes."""
import argparse
from contextlib import closing
from datetime import datetime, timedelta
from decimal import Decimal
import json
import os
from pathlib import Path
import re
import sqlite3
from urllib.request import Request, build_opener
from zoneinfo import ZoneInfo

from integrations.config import secret
import performance
import projects


def report(label, day, current, previous, limit=None):
    if current is None or previous is None:
        raise RuntimeError("Отчёт ещё формируется")
    lines = [f"📊 {label} · Директ · {day:%d.%m.%Y}"]
    if not current:
        return '\n'.join(lines + ["Нет строк за день. Проверьте период, кабинет и показы. Расход неизвестен."])
    views, clicks, cost = map(sum, zip(*current.values()))
    lines += [f"Расход с НДС {cost:.2f} ₽", f"Показы {views} · клики {clicks}"]
    if views:
        lines.append(f"CTR {100*clicks/views:.2f}%")
    if clicks:
        lines.append(f"Средняя цена клика {cost/clicks:.2f} ₽")
    if limit is not None and cost >= limit:
        lines.append(f"⚠️ Достигнут дневной порог кабинета {limit:.2f} ₽.")
    if previous:
        _, old_clicks, old_cost = map(sum, zip(*previous.values()))
        lines.append(f"Неделю назад · {old_cost:.2f} ₽ · клики {old_clicks}")
        if cost > old_cost and clicks < old_clicks:
            lines.append("⚠️ Расход вырос, кликов меньше. Проверьте цену и состав трафика.")
        if previous.keys() - current.keys():
            lines.append(f"Без строк по сравнению с прошлой неделей · {len(previous.keys()-current.keys())} камп. Проверьте расписание.")
    else:
        lines.append("Для сравнения неделю назад нет данных.")
    lines.append("Кампании по расходу · до пяти")
    ranked = sorted(current.items(), key=lambda item: (-item[1][2], item[0]))
    for cid, (shows, count, spend) in ranked[:5]:
        lines.append(f"№{cid} · {spend:.2f} ₽ · показы {shows} · клики {count}")
    stalled = [str(cid) for cid, (shows, count, _) in ranked if shows and not count]
    if stalled:
        lines.append(f"⚠️ Показы без кликов · {len(stalled)} камп. Первые номера " + ', '.join(stalled[:5]))
    from priorities import tasks
    lines.append("Что проверить сегодня · по приоритету")
    lines.extend(f"{i}. {item}" for i,item in enumerate(tasks(current,previous,limit),1))
    lines.append("Данные о заявках и продажах не включены.")
    return '\n'.join(lines)


def telegram(token, chat, text):
    if not re.fullmatch(r'[0-9]+:[A-Za-z0-9_-]+', token) or not re.fullmatch(r'-?[1-9][0-9]{0,18}',chat):
        raise ValueError
    req = Request(f'https://api.telegram.org/bot{token}/sendMessage',
                  data=json.dumps(dict(chat_id=chat,text=text)).encode(),
                  headers={'Content-Type':'application/json'})
    with build_opener(performance.NoRedirect).open(req,timeout=15) as response:
        payload = json.load(response)
    if payload.get('ok') is not True or str(payload['result']['chat']['id']) != chat:
        raise RuntimeError
    return int(payload['result']['message_id'])


def deliver(path, login, day, chat, text, token=None):
    token = token or secret('REPORT_BOT_TOKEN')
    if not re.fullmatch(r'[0-9]+:[A-Za-z0-9_-]+', token) or not re.fullmatch(r'-?[1-9][0-9]{0,18}',chat):
        raise ValueError
    path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS deliveries(login TEXT,day TEXT,chat TEXT,status TEXT,PRIMARY KEY(login,day,chat))')
        key = login,str(day),chat
        if not db.execute("INSERT OR IGNORE INTO deliveries VALUES (?,?,?,'uncertain')",key).rowcount:
            return db.execute('SELECT status FROM deliveries WHERE login=? AND day=? AND chat=?',key).fetchone()[0]
        db.commit()
        message = telegram(token,chat,text() if callable(text) else text)
        status = f'sent {message}'
        db.execute('UPDATE deliveries SET status=? WHERE login=? AND day=? AND chat=?',(status,*key))
        return status


def run(send=False, kind="day"):
    if send and secret('REPORT_ENABLED',required=False) != 'yes':
        raise ValueError
    login = secret('REPORT_LOGIN')
    label = secret('REPORT_LABEL')
    if login == 'demo' or projects.profiles() != ['demo',login] or len(label)>80 or not label.isprintable():
        raise ValueError
    if secret('REPORT_CURRENCY') != 'RUB':
        raise ValueError
    paired = None
    if send and secret('REPORT_WIZARD',False)=='yes':
        from telegram_wizard import destination
        paired = destination(login)
        if kind not in paired[2].split(','):
            raise ValueError
    raw = secret('REPORT_DAILY_LIMIT',required=False)
    if raw and (not re.fullmatch(r'[0-9]{1,10}(?:[.][0-9]{1,2})?',raw) or Decimal(raw)<=0):
        raise ValueError
    today = datetime.now(ZoneInfo('Europe/Moscow')).date()
    day = today-timedelta(days=1)
    if kind not in ('day','week','month'):
        raise ValueError
    token = secret('YANDEX_DIRECT_OAUTH_TOKEN')
    def fetch(start,end):
        return performance.campaign_stats(login,str(start),str(end),token)
    def prepare():
        if kind == 'day':
            prior = day-timedelta(days=7)
            return report(label,day,fetch(day,day),fetch(prior,prior),Decimal(raw) if raw else None)
        from periodic_report import build
        from owner_insights import periods
        now,old = periods(kind,today)
        data = {pair:fetch(*pair) for pair in (now,old)}
        if None in data.values():
            raise RuntimeError
        return lambda: build(label,kind,today,lambda a,b:data[a,b],secret('REPORT_AI',False)=='yes')
    text = prepare()
    if not send:
        return text() if callable(text) else text
    chat = paired[1] if paired else secret('REPORT_CHAT_ID')
    path = Path.home()/'.local/share/aidirectolog/deliveries.sqlite3'
    key = day if kind=='day' else f'{kind}:{day if kind=="week" else today.replace(day=1)-timedelta(days=1)}'
    return deliver(path,login,key,chat,text,paired[0] if paired else None)


def scheduled(today):
    allowed = secret('REPORT_PERIODS',False) or 'day'
    if secret('REPORT_WIZARD',False)=='yes':
        from telegram_wizard import destination
        allowed = destination(secret('REPORT_LOGIN'))[2]
    enabled = set(allowed.split(','))
    if enabled - {'day','week','month'}:
        raise ValueError
    return [kind for kind,due in [('day',True),('week',today.weekday()==0),('month',today.day==1)] if due and kind in enabled]




if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--send',action='store_true')
    parser.add_argument('--period',choices=['day','week','month','scheduled'],default='day')
    parser.add_argument('--guide',action='store_true')
    parser.add_argument('--test-chat',action='store_true')
    args = parser.parse_args()
    if args.guide:
        from telegram_guide import STEPS
        for title,body in STEPS:
            print(title,body,sep='\n')
        raise SystemExit
    if args.test_chat:
        if args.send:
            parser.error('Для теста уберите --send')
        try:
            print(telegram(secret('REPORT_BOT_TOKEN'),secret('REPORT_CHAT_ID'),
                  'Проверка подключения отчётов. Подтвердите специалисту, что сообщение пришло в нужный чат.'))
        except Exception:
            raise SystemExit('Тест не подтверждён. Сначала проверьте чат.')
        raise SystemExit
    try:
        kinds = scheduled(datetime.now(ZoneInfo('Europe/Moscow')).date()) if args.period=='scheduled' else [args.period]
        failed = False
        for kind in kinds:
            try:
                result = run(args.send,kind)
                print(kind,result)
                failed |= result=='uncertain'
            except Exception:
                failed = True
        if failed:
            raise RuntimeError
    except Exception:
        raise SystemExit('Проверьте конфигурацию, готовность отчёта и журнал доставки. Секреты скрыты.')
