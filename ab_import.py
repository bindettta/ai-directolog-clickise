"""Reconcile two dedicated Direct campaigns against an anonymised CRM export."""
import csv
import json
import math
from ab_csv import join, read_rows, numbers, ImportIssue
from datetime import date
from decimal import Decimal
from urllib.request import Request, urlopen
from integrations.config import secret
from pathlib import Path

HEADER='Участник;Кампания;Категория;Расход;Заявка;Качественная;Продажа;Маржа;Возврат'


def direct(ids,start,end):
    params=dict(SelectionCriteria=dict(DateFrom=start,DateTo=end,Filter=[dict(Field='CampaignId',Operator='IN',Values=ids)]),
                FieldNames=['CampaignId','Cost'],ReportName='AB '+' '.join(ids+[start,end]),
                ReportType='CAMPAIGN_PERFORMANCE_REPORT',DateRangeType='CUSTOM_DATE',
                Format='TSV',IncludeVAT='YES',IncludeDiscount='NO')
    headers={'Authorization':'Bearer '+(secret('YANDEX_DIRECT_OAUTH_TOKEN',False) or (Path.home()/'.secrets/yandex-direct-token').read_text().strip()),
             'Client-Login':secret('YANDEX_DIRECT_CLIENT_LOGIN',False) or (Path.home()/'.secrets/aidirectolog-login').read_text().strip(),'Content-Type':'application/json',
             'returnMoneyInMicros':'false','skipReportHeader':'true','skipReportSummary':'true'}
    req=Request('https://api.direct.yandex.com/json/v5/reports',json.dumps(dict(params=params)).encode(),headers)
    with urlopen(req,timeout=10) as r:
        if r.status!=200:
            raise ValueError
        rows=list(csv.DictReader(r.read(65536).decode('utf-8-sig').splitlines(),delimiter='\t'))
        if len(rows)!=2:
            raise ValueError
        return {r['CampaignId']:Decimal(r['Cost']) for r in rows}


def prepare(p,header):
    ids=p['ids']
    if not isinstance(ids,list) or len(ids)!=2 or not all(isinstance(i,str) and i.isascii() and i.isdigit() and 0<len(i)<=15 and not i.startswith('0') for i in ids) or ids[0]==ids[1]:
        raise ValueError
    start,end=p['start'],p['end']
    if not date.fromisoformat(start)<=date.fromisoformat(end)<date.today():
        raise ValueError
    raw=p.pop('crm')
    rows=join(raw,p.pop('outcomes')) if 'outcomes' in p else read_rows(raw,HEADER)
    groups={(i,c):[0]*6 for i,k in zip(ids,'AB') for g in p[k] for c in g}
    users=set()
    samples={i:[] for i in ids}
    for uid,i,c,*fields in rows:
        if not uid.strip() or uid.strip() in users or (i,c) not in groups or len(fields)!=6:
            raise ValueError
        users.add(uid.strip())
        cost,l,q,s,m,r=nums=numbers(fields)
        if not s<=q<=l<=1 or r>m or (not s and m):
            raise ValueError
        samples[i].append(float(m-r-cost))
        groups[i,c]=[x+y for x,y in zip(groups[i,c],nums)]
    if not all(samples.values()):
        raise ValueError
    costs={i:sum(v[0] for (j,c),v in groups.items() if j==i) for i in ids}
    if p.get('sync') is True and direct(ids,start,end)!=costs:
        raise ImportIssue('Расходы не совпадают с Директом. Сверьте период, кампании и НДС.')
    p['csv']='\n'.join([header]+[';'.join([k,c,*map(str,v)]) for k,i in zip('AB',ids) for (j,c),v in groups.items() if j==i])
    a,b=samples.values()
    p['confirmed']='Нет вывода'
    info=f'Участников A/B {len(a)}/{len(b)}. '+('Расходы сверены с Директом. ' if p.get('sync') is True else 'Без сверки с Директом. ')
    if len(a)!=len(b) or len(a)<100 or min(sum(x>0 for x in arm) for arm in (a,b))<20:
        return info+'Нужны равные группы, от 100 участников и 20 положительных результатов в каждой.'
    import statistics
    se=math.sqrt((statistics.variance(a)+statistics.variance(b))/len(a))
    if not se:
        return info+'Недостаточно вариации.'
    delta=(sum(b)-sum(a))/len(a)
    prob=math.erfc(abs(delta)/se/math.sqrt(2))
    if prob<.05:
        p['confirmed']='B' if delta>0 else 'A'
    return info+f'Разница B−A {delta:.2f} ₽ на участника. Двусторонняя нормальная оценка p={prob:.4g}.'
