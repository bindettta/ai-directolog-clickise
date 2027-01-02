"""Private post-moderation gate. Never changes bids or budgets."""
from datetime import datetime
from zoneinfo import ZoneInfo
from html import escape
import json
import os
import secrets
import time
from launch_flow import event


def enabled(account):
    return account != 'demo' and account == os.getenv('CLICKISE_ACTIVATION_LOGIN') == os.getenv('CLICKISE_MODERATION_LOGIN') and os.getenv('REPORT_CURRENCY')=='RUB'


def unused(row,item,today):
    stats=row.get('Statistics') or {}
    return (row.get('Id')==item['campaign'] and row.get('Name')==item['name']
            and row.get('Currency')=='RUB' and row.get('StartDate')==today
            and row.get('State')=='SUSPENDED' and row.get('Status')=='ACCEPTED'
            and all(type(stats.get(k)) is int and stats[k]==0 for k in ('Clicks','Impressions')))


def prepare(store,api,item,confirm='',*,commit=False):
    import moderation as m
    cid=item['campaign']
    account=store.key[0]
    state=store.get('current','control') or {}
    rule=store.get('current',f'guard_{cid}') or {}
    pulse=store.get('current',f'pulse_{cid}') or {}
    today=str(datetime.now(ZoneInfo('Europe/Moscow')).date())
    if (not enabled(account) or api.client_login!=account or
        store.get('current',f'direct_{cid}')!=item or state.get('status')!='Согласовано'
        or state.get('version')!=item['version'] or rule.get('version')!=item['version']
        or rule.get('campaign')!=cid or rule.get('mode','auto')!='auto'
        or not 0<rule['limit']<=item['cap']<=state['limit']
        or pulse.get('rule')!=rule or pulse.get('day')!=today
        or not 0<=time.time()-pulse['stamp']<=180 or not 0<=pulse['spent']<rule['limit']):
        raise ValueError('Нужны согласование и свежая проверка автостопа')
    records=[store.get('current',f'direct_{n}') for n in store.get('current','direct_ids') or []]
    if item not in records or sum(x['cap'] for x in records)>state['limit']:
        raise ValueError('Проверьте общий лимит')
    first=pulse.get('first',False)
    live=m.snapshot(api,item,ad_status='ACCEPTED',first=first)
    campaign=live['campaign']
    if first and (not unused(campaign,item,today) or state.get('spent')
                  or store.get('current',f'submitted_{cid}')!=item):
        raise ValueError('Первый запуск не подтверждён')
    evidence='Нет строки расхода. За всё время 0 показов и 0 кликов.' if first else f'Расход с понедельника {pulse["spent"]} ₽.'
    amount=(campaign.get('DailyBudget') or {}).get('Amount')
    if (campaign['Status']!='ACCEPTED' or campaign['StartDate']>today
        or (campaign.get('EndDate') or today)<today or type(amount)!=int
        or not 0<amount<=(rule['limit']-pulse['spent'])*1000000):
        raise ValueError('Проверьте модерацию, даты и дневной лимит')
    key=f'launch_check_{cid}'
    payload=[state,item,rule,live,today]
    if store.get(f'activation-{cid}','reserved'):
        raise ValueError('Повтор запуска заблокирован')
    if not commit:
        nonce=secrets.token_urlsafe(24)
        store.put('current',key,[nonce,time.time(),payload])
        return (f'<h2>Проверка запуска №{cid}</h2><p>Дневной бюджет {amount/1000000:.2f} ₽. '
                f'{evidence} Лимит {rule["limit"]} ₽. '
                'Отчёты запаздывают. Запуск приведёт к расходам.</p><pre style="white-space:pre-wrap">'
                +escape(json.dumps(live,ensure_ascii=False,indent=2))+'</pre>'+m.form(store,cid,launch=nonce))
    saved=store.get('current',key)
    if (not saved or not confirm or saved[0]!=confirm or saved[2]!=payload or not 0<=time.time()-saved[1]<=120
        or store.get('current',f'guard_{cid}')!=rule or store.get('current','control')!=state
        or store.get('current',f'pulse_{cid}')!=pulse):
        raise ValueError('Повторите сверку')
    store.claim(key,saved)
    store.reserve(f'activation-{cid}')
    event(store,f'№{cid} · подтверждён запрос запуска')
    try:
        m.action(api,'campaigns','resume',[cid])
        if m.inspect_campaign(api,item)['State']!='ON':
            raise ValueError
    except Exception:
        event(store,f'№{cid} · запуск не подтверждён, проверьте кабинет без повтора')
        raise
    event(store,f'№{cid} · Директ подтвердил ON')
    return 'Директ подтвердил включение кампании. Проверьте фактические показы.'
