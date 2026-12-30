"""Local state machine. Operator or agent maps natural replies to events."""
from pathlib import Path
import json,sys,os,tempfile
Q=json.loads((Path(__file__).resolve().parents[1]/'assets/questions.json').read_text('utf8'))
keys={q['id']:q for q in Q}
sections=['Направление и цель','Квалификация и данные','Обещания и оформление','Материалы','Согласование и отчётность','Условия и цены из предварительной сверки']
def active(q,s):
    if q['id'] in s['omit']:return False
    if q['id'] in ('history','frequency','expiry'):
        parent={'history':'direct','frequency':'repeat','expiry':'promo'}[q['id']]
        if s['answers'].get(parent,{}).get('text','').strip().casefold() in ('нет','не было','не запускали','нет акций','никогда'):return False
        if s['answers'].get(parent,{}).get('text','').strip().casefold()=='да':return True
    return not q['when'] or q['id'] in s['include']

def next_step(s):
    if s.get('finished'):return {'status':'finished'}
    key=s.get('current')
    if not key:
        key=next((q['id'] for q in Q if active(q,s) and q['id'] not in s['answers']),None)
    if not key:
        pending=[keys[k]['label'] for k,v in s['answers'].items() if v['state']=='later' and active(keys[k],s)]
        return {'status':'deferred' if pending else 'ready','later':pending}
    return {'status':'ask','id':key,'question':keys[key]['question'],'buttons':['Вернуться позже','Пропустить','Показать бриф']}

def transition(s,e):
    for group,other in [('include','omit'),('omit','include')]:
        for k in e.get(group,[]):
            if k not in keys:raise ValueError(k)
            if k not in s[group]:s[group].append(k)
            if k in s[other]:s[other].remove(k)
    a=s['answers'];op=e.get('action','next')
    if op=='finish':s['finished']=True;return
    if op in ('back','return','edit','resume'):
        s['finished']=False
        if op=='resume':return
        key=e.get('id')
        if not key and op=='return':key=next((k for k,v in a.items() if v['state']=='later' and active(keys[k],s)),None)
        if not key and op=='back':key=next(reversed(a),None)
        if key and key not in keys:raise ValueError(key)
        s['current']=key
        return
    if op not in ('answer','later','skip','unknown','next','preview'):raise ValueError(op)
    vals=dict(e.get('answers',{}))
    if op in ('answer','later','skip','unknown'):
        k=e.get('id') or next_step(s).get('id')
        if not k:raise ValueError('Укажите поле')
        if op=='answer':vals[k]=e['text']
        else:vals[k]={'state':op}
    for k,v in vals.items():
        if k not in keys:raise ValueError(k)
        if isinstance(v,str):v={'text':v}
        state=v.get('state','answer')
        if state not in ('answer','later','skip','unknown'):raise ValueError(state)
        text=v.get('text','').strip()
        if state=='answer' and not text:raise ValueError(k)
        if state!='answer':text=''
        a.pop(k,None)
        a[k]={'state':state,'text':text,'source':v.get('source','клиент')}
        if s.get('current')==k:s.pop('current',None)
    for k,p in [('direct','history'),('repeat','frequency'),('promo','expiry')]:
        if k in vals and not active(keys[p],{**s,'include':[p],'omit':[]}):
            a.pop(p,None)

def render(s):
    a=s['answers']
    name=a.get('business',{}).get('text') or 'Рекламный проект'
    out=['# '+name+' · Бриф на рекламу в Яндекс Директе']
    for i,title in enumerate(sections,1):
        block=[]
        for q in Q:
            k=q['id'];v=a.get(k,{})
            if q['section']!=i or v.get('state')!='answer' or k in s['omit']:continue
            extra='' if v['source']=='клиент' else ' ('+v['source']+')'
            block.append('**'+q['label']+'**  \n'+v['text']+extra)
        if block:out+=['## '+title,*block]
    gaps=[q['label'] for q in Q if active(q,s) and (a.get(q['id'],{}).get('state') in ('unknown','later') or (q['id'] in ('offer','geo','goal','budget') and a.get(q['id'],{}).get('state')!='answer'))]
    if gaps:out+=['## Что пока неизвестно','\n'.join('- '+g for g in gaps)]
    return '\n\n'.join(out)+'\n'

def write(path,text):
    with tempfile.NamedTemporaryFile('w',encoding='utf8',dir=path.parent,delete=False) as t:t.write(text)
    os.replace(t.name,path)

def main():
    w=Path(sys.argv[1]);w.mkdir(exist_ok=True,parents=True)
    file=w/'state.json'
    s=json.loads(file.read_text('utf8')) if file.exists() else {'answers':{},'include':[],'omit':[]}
    e=json.loads(Path(sys.argv[2]).read_text('utf-8-sig')) if len(sys.argv)>2 else {}
    transition(s,e)
    write(file,json.dumps(s,ensure_ascii=False,indent=2))
    write(w/'brief.md',render(s))
    print(json.dumps(next_step(s),ensure_ascii=False))
if __name__=='__main__':main()
