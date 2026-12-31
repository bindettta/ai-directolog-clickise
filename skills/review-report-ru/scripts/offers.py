"""Internal planning and evidence validation. No model or network access."""
import json,re,sys
from pathlib import Path
def read(p):return json.loads(Path(p).read_text('utf-8-sig'))
def norm(s):return ' '.join(re.findall(r'\w+',s.casefold().replace('ё','е')))
def check_claims(text, evidence):
    # Reject unsupported quantities with their units and high-risk promises.
    def claims(value):
        value=re.sub(r'(?<=\d)[ \u00a0](?=\d{3}\b)','',value.lower().replace('ё','е'))
        pattern=r'\d+(?:[.,]\d+)?\s*(?:%|₽|руб\w*|час\w*|минут\w*|дн\w*|день|месяц\w*|лет|год\w*)?|\b(?:бесплат\w*|гаранти\w*|скидк\w*|рассроч\w*|подарок)\b'
        return {re.sub(r'\s+','',m).replace(',','.') for m in re.findall(pattern,value)}
    for pattern in (r'без (?:лишнего )?шума|тихи[йемх]|тишин\w*|звукоизоляци\w*',
                    r'без доплат|без скрытых платежей|фиксированн\w+ цен\w*',
                    r'бассейн\w*', r'без очеред\w*'):
        if re.search(pattern,text,re.I) and not re.search(pattern,evidence,re.I):
            raise ValueError('Нужно подтверждение преимущества из брифа.')
    if claims(text)-claims(evidence):
        raise ValueError('Цифры или обещания требуют подтверждения в источнике.')


def rank(stats):
    rows=[]
    for name,groups in stats.get('data',[])[:stats.get('split',0)]:
        n=sum(i for i,_ in groups)
        if not n:continue
        samples=[qs[0] for _,qs in groups if qs]
        rows.append(dict(topic=name,count=n,companies=sum(i>0 for i,_ in groups),examples=samples[:4]))
    return sorted(rows,key=lambda r:(-r['count'],-r['companies'],r['topic']))[:5]
def check(stats,result,context):
    top=[x['topic'] for x in rank(stats)]
    mapping=result.get('motives',{})
    if not isinstance(mapping,dict) or any(not isinstance(mapping.get(t),str) or not mapping[t].strip() for t in top):
        raise ValueError('Разбери все ведущие темы: '+str(top))
    sources=context.get('sources') or {'brief':context.get('brief',''),'site':context.get('site','')}
    refs=result.get('evidence',{})
    ads={}
    for channel,width in [('search',3),('rsya',5)]:
        rows=result.get(channel)
        if not isinstance(rows,list) or len(rows)>10:raise ValueError(channel)
        proofs=refs.get(channel,[])
        if len(proofs)!=len(rows):raise ValueError('Для каждого примера нужно основание: '+channel)
        seen=set();angles=set();heads=set()
        for row,proof in zip(rows,proofs):
            if not isinstance(row,list) or len(row)!=width or not all(isinstance(z,str) and z.strip() for z in row):raise ValueError(channel)
            angle=norm(proof.get('benefit',''))
            key=norm(row[1]+' '+row[2])
            if not angle or angle in angles or key in seen or norm(row[1]) in heads:raise ValueError('Повтор выгоды или объявления: '+row[1])
            seen.add(key);angles.add(angle);heads.add(norm(row[1]))
            if not proof.get('topic') or not proof.get('service') or not proof.get('facts'):raise ValueError('Нет мотива, услуги или факта')
            for source,quote in proof['facts']:
                if not isinstance(quote,str) or len(quote.split())<3 or source not in sources or ' '.join(quote.split()) not in ' '.join(str(sources[source]).split()):
                    raise ValueError('Сверь источник и дословную выдержку: '+str(source))
            check_claims(" ".join(row[1:])," ".join(q for _,q in proof["facts"]))
            if len(set(re.findall(r'\b(?:all|олл|все|всё)[ -]*(?:on|на|он)[ -]*([46])\b',' '.join(row[1:]),re.I)))>1:raise ValueError('Две методики в одном объявлении')
            if width==5 and norm(row[3]) in (norm(row[1]),norm(row[2])):raise ValueError('Баннер дублирует текст')
        ads[channel]=rows
    if top and any(ads.values()) and not any(p['topic'] in top for ch in ads for p in refs.get(ch,[])) and not result.get('no_match'):
        raise ValueError('Ни одна ведущая тема не использована. Проверь основания либо запиши no_match.')
    return ads
if __name__=='__main__':
    stats=read(sys.argv[1])
    if len(sys.argv)==2:print(json.dumps(rank(stats),ensure_ascii=False,indent=2))
    else:
        raw=read(sys.argv[2]);ctx=read(sys.argv[3])
        ads=check(stats,raw,ctx)
        opts={k:raw[k] for k in ('heading','note','title','label','all') if k in raw}
        Path(sys.argv[4]).write_text(json.dumps({**opts,**ads},ensure_ascii=False,indent=2),'utf8')
