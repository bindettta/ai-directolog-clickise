"""Read-only priorities from owner reports and confirmed experiment starts."""
from datetime import date,timedelta
from collections import Counter
import json
from sales_budget import net


def collect(read,today,cards,warnings):
    actions=[]
    counts=Counter()
    periods={}
    latest={}
    for project,campaign,start,end,raw in read('sales',
        'SELECT project,campaign,start,end,payload FROM reports ORDER BY end DESC,start ASC,rowid DESC'):
        try:
            a,b=date.fromisoformat(start),date.fromisoformat(end)
            key=(project,campaign,a,b)
            if b>today or key in periods:
                continue
            periods[key]=None
            v,closed=json.loads(raw)
            value=net(v)
            backlog=v['leads']-v['handled']
            if not isinstance(project,str) or not isinstance(campaign,str) or a>b or not 0<=v['paid']<=v['quality']<=v['handled']<=v['leads']:
                raise ValueError
            periods[key]=(value,closed is True and not backlog,v)
            latest.setdefault((project,campaign),key)
        except (ValueError,TypeError,KeyError):
            warnings.append('Ошибка в отчёте о продажах. Проверьте версии.')
    for (project,campaign),key in latest.items():
        _,_,a,b=key
        value,final,v=periods[key]
        title=f'{campaign} · {a} — {b}'
        info=[f'Остаток {value:+} ₽' if final else f'Предварительно {value:+} ₽']
        notes=[]
        rank=3
        missed=v['leads']-v['handled']
        if missed:
            counts['pending']+=missed
            notes.append(f'Без обработки {missed}. Сверить звонки и ответить.')
            rank=0
        if v['spent'] and not v['leads']:
            notes.append(f"Расход {v['spent']} ₽ без заявок. Проверить форму и цели.")
            rank=0
        if v['handled']>v['quality']:
            info.append(f"Нецелевых {v['handled']-v['quality']}")
        if v['quality']>v['paid']:
            info.append(f"Целевых без оплаты {v['quality']-v['paid']}")
        if final:
            if value<0:
                counts['loss']+=1
                notes.append(f'До покрытия рекламы не хватает {abs(value)} ₽. Сверить маржу и возвраты.')
                rank=0
            if v['quality'] and not v['paid']:
                notes.append('Нет оплат по целевым заявкам. Проверить причины отказов.')
                rank=min(rank,1)
            if a.toordinal()>(b-a).days+1:
                previous=periods.get((project,campaign,a-(b-a)-timedelta(days=1),a-timedelta(days=1)))
                if previous and previous[1]:
                    diff=value-previous[0]
                    info.append(f'Изменение {diff:+} ₽')
                    if diff<0:
                        counts['down']+=1
                        notes.append(f'Остаток снизился с {previous[0]} до {value} ₽. Сравнить цену заявки и оплаты.')
                        rank=min(rank,1)
        elif not missed:
            notes.append('Уточнить срок закрытия оплат и возвратов.')
            rank=2
        if notes:
            actions.append((rank,'sales',f'{project} · {title} · ' + ' '.join(notes)))
        cards[project].append(('sales',title,' · '.join(info)))
    for project,name,ref,started,days,lag in read('ab',"""
        SELECT t.project,t.name,t.ref,t.started,t.days,t.lag FROM trials t
        WHERE NOT EXISTS (SELECT 1 FROM rounds r WHERE r.name=t.name AND r.ref=t.ref
        AND json_extract(r.body,'$.project')=t.project AND json_extract(r.body,'$.ready')=1)
        ORDER BY t.started"""):
        try:
            stop=date.fromisoformat(started)+timedelta(days=days)
            check=stop+timedelta(days=lag)
            title=f'A/B · {name} №{ref}'
            cards[project].append(('autotarget',title,f'Проверить расход {stop}, подвести итог {check}'))
            if today>=stop:
                counts['due']+=1
                note=f'Срок оценки {check}. Сверить оплаты и подвести итог.' if today>=check else f'Проверить завершение показов. Дождаться оплат до {check}.'
                actions.append((1,'autotarget',f'{project} · {title} · {note}'))
        except (ValueError,TypeError,OverflowError):
            warnings.append('Проверьте даты эксперимента.')
    return counts,[(link,('Срочно','Сегодня','Уточнить')[rank]+' · '+text) for rank,link,text in sorted(actions)]
