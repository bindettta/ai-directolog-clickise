"""Summarise like-for-like search experiments without mixing reversed arms."""
from collections import defaultdict, Counter
from ab_csv import ImportIssue

AUTO='Автотаргетинг'
FACTORS=(AUTO,'Объявление','Предложение','Ключевые фразы','Посадочная страница')


def clean(value,limit):
    if not isinstance(value,str) or len(value)>limit:
        raise ImportIssue('Проверьте длину и формат полей эксперимента.')
    return ' '.join(value.split())


def validate(p):
    kind=p.get('kind',AUTO)
    if kind not in FACTORS:
        raise ImportIssue('Выберите один фактор.')
    p['kind']=kind
    for field in ('niche','project'):
        p[field]=clean(p.get(field,''),80)
    if bool(p['niche'])!=bool(p['project']):
        raise ImportIssue('Укажите и нишу, и проект для сравнения.')
    if kind!=AUTO:
        if not p['niche']:
            raise ImportIssue('Заполните нишу и проект.')
        for k in 'AB':
            if p[k]!=[[k]]:
                raise ImportIssue('Используйте код A или B в графе категории.')
            p['label'+k]=clean(p.get('label'+k),240)
        if not p['labelA'] or not p['labelB'] or p['labelA']==p['labelB']:
            raise ImportIssue('Укажите два разных варианта.')
        if p.get('single') is not True:
            raise ImportIssue('Подтвердите, что менялся один фактор.')


def label(p,k):
    if p['kind']!=AUTO:
        return p['label'+k]
    return ' / '.join(sorted(' + '.join(sorted(group)) for group in p[k]))


def summaries(rows):
    groups=defaultdict(Counter)
    projects=defaultdict(set)
    for p in rows:
        if not p.get('niche') or not p.get('project') or not p.get('single'):
            continue
        a,b=label(p,'A'),label(p,'B')
        key=(p['niche'].casefold(),p['kind'],*sorted((a,b)))
        counts=groups[key]
        if p['ready'] is not True or p['result'] not in ('A','B'):
            counts['unknown']+=1
            continue
        counts['first' if label(p,p['result'])==key[2] else 'second']+=1
        projects[key].add(p['project'].casefold())
    output=[]
    for key,c in groups.items():
        niche,kind,a,b=key
        total=sum(c.values())
        n=len(projects[key])
        advice='Мало данных для повторного теста по истории.'
        if c['first']+c['second']>=5 and n>=2:
            advice='Устойчивого преимущества нет.'
            if max(c['first'],c['second'])/total>=.7:
                winner=a if c['first']>c['second'] else b
                advice=f'Чаще выигрывал вариант «{winner}». Проверьте его на новой аудитории.'
        output.append(dict(niche=niche,kind=kind,first=a,second=b,wins1=c['first'],wins2=c['second'],
                           unknown=c['unknown'],projects=n,advice=advice))
    return output
