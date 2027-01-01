"""Owner-only CRM connection check. Never persist deal records or follow redirects."""
from collections import Counter
from html import escape
import json
import re
from urllib.error import HTTPError
from urllib.request import build_opener, HTTPRedirectHandler, Request

NAMES = {'amo':'amoCRM', 'bitrix':'Битрикс24'}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def config(folder, provider):
    path = folder / ('clickise-crm-' + provider + '.json')
    if path.is_symlink() or path.stat().st_mode & 0o077:
        raise ValueError
    return json.loads(path.read_text())


def request(provider, cfg):
    if provider == 'amo':
        host = cfg['host']
        token = cfg['token']
        if not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,62}\.amocrm\.ru', host) or not re.fullmatch(r'[\w.~-]+',token,re.ASCII):
            raise ValueError
        return Request('https://'+host+'/api/v4/leads?limit=50&order[created_at]=desc',
                       headers={'Authorization':'Bearer '+token})
    if provider != 'bitrix':
        raise ValueError
    url = cfg['webhook']
    if not re.fullmatch(r'https://[a-z0-9][a-z0-9-]{0,62}\.bitrix24\.ru/rest/[1-9][0-9]*/[a-zA-Z0-9_-]+/',url):
        raise ValueError
    body = dict(entityTypeId=2, select=['id','categoryId','stageId'],order={'createdTime':'DESC'},start=0)
    return Request(url+'crm.item.list.json',json.dumps(body).encode(),{'Content-Type':'application/json'})


def sample(provider,cfg):
    req = request(provider,cfg)
    with build_opener(NoRedirect()).open(req, timeout=8) as response:
        if response.status == 204 and provider == 'amo':
            return Counter()
        body = response.read(4000001)
        if response.status != 200 or len(body)>4000000:
            raise ValueError
        data = json.loads(body)
    rows = data['_embedded']['leads'] if provider=='amo' else data['result']['items']
    if not isinstance(rows,list) or len(rows)>50:
        raise ValueError
    counts = Counter()
    for row in rows:
        pipe,stage = (row['pipeline_id'],row['status_id']) if provider=='amo' else (row['categoryId'],row['stageId'])
        if not str(pipe).isdigit() or not isinstance(stage,(str,int)) or not stage:
            raise ValueError
        counts[f'Воронка {pipe} · этап {stage}']+=1
    return counts


def page(folder,action=''):
    cards=[]
    for provider,name in NAMES.items():
        state='Доступ ещё не настроен'
        try:
            request(provider,config(folder,provider))
            state='Настройки найдены. Проверьте доступ.'
        except FileNotFoundError:
            pass
        except (ValueError,TypeError,OSError,KeyError):
            state='Проверьте настройки и права файла на сервере.'
        result=''
        if action in ('demo-'+provider,'read-'+provider):
            demo=action.startswith('demo')
            try:
                counts=(Counter({'Новая заявка':4,'Обсуждают условия':3,'Успешно закрыта':2,'Отказ':1})
                        if demo else sample(provider,config(folder,provider)))
                title='Учебный пример' if demo else 'Доступ подтверждён · до 50 последних сделок'
                result=f'<h3>{title}</h3><p>Всего в выборке — {sum(counts.values())}</p>'
                result+=''.join(f'<p>{escape(label)} — {count}</p>' for label,count in counts.items())
                if not counts:
                    result+='<p>Видимых сделок нет. Проверьте права пользователя.</p>'
            except HTTPError as exc:
                result='<p>Проверьте срок доступа и права чтения.</p>' if exc.code in (401,403) else '<p>CRM отклонила запрос. Проверьте адрес и повторите позже.</p>'
            except (OSError,ValueError,TypeError,KeyError,RecursionError):
                result='<p>Подключение не подтверждено. Проверьте настройки и доступность CRM.</p>'
        cards.append(f'<section><h2>{name}</h2><p>{state}</p><form method="post"><button name="action" value="demo-{provider}">Учебный пример</button> <button name="action" value="read-{provider}">Проверить доступ</button></form>{result}</section>')
    return ("""<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>CRM · Clickise</title><style>body{max-width:760px;margin:auto;padding:20px;background:#eff4f7;color:#152943;font:17px/1.5 system-ui}section{background:white;border-radius:16px;padding:18px;margin:14px 0}button{background:#006556;color:white;border:0;border-radius:8px;cursor:pointer;padding:12px;margin:4px;font:inherit}a{color:#006556}</style>
<a href="/owner/center">← Центр управления</a><h1>Как заявки становятся продажами</h1><a href="/owner/sales">Нет CRM? Ввести продажи вручную</a>
<p>CRM — журнал работы с клиентами. Например, человек оставил заявку на баню, администратор уточнил дату, клиент внёс предоплату. Это одна сделка на разных этапах. Путь между этапами называют воронкой.</p>
<p>Начните с учебного примера. В нём вымышленные данные. Проверка доступа читает сделки из выбранной системы и показывает количество по кодам этапов. Ничего в CRM не меняет.</p>"""+''.join(cards)+"""
<section><h2>Что попросить у клиента</h2><p>Подскажите, в какой CRM вы ведёте заявки? Нужна помощь администратора для доступа к сделкам только на чтение. Покажите, где отмечаете качественную заявку, оплату и возврат, а также где хранится код рекламного перехода. Пароли и ключи в чат не отправляйте.</p>
<p>Для amoCRM администратор настраивает интеграцию и токен доступа. Для Битрикс24 нужен входящий вебхук пользователя с правом чтения сделок. Настройки размещаются на сервере.</p>
<p>Успешная сделка не всегда означает оплату. До расчёта прибыли сверьте этапы с реальными платежами.</p><a href="/owner/autotarget">Перейти к анализу A/B по CSV</a></section></html>""").encode()


def handle(h, folder):
    action=''
    if h.command=='POST':
        try:
            n=int(h.headers.get('Content-Length',0))
            if not 0<n<=64 or h.headers.get_content_type()!='application/x-www-form-urlencoded':
                raise ValueError
            raw=h.rfile.read(n).decode('ascii')
            if not re.fullmatch('action=(demo|read)-(amo|bitrix)',raw):
                raise ValueError
            action=raw[7:]
        except ValueError:
            return h.send_error(400)
    return h.reply(page(folder,action))
