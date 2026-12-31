import json,sys,re
from pathlib import Path
source,target,*extra=sys.argv[1:]
def read(p):return json.loads(Path(p).read_text('utf-8-sig'))
x=read(source);opt=read(extra[0]) if extra else {}
ads=opt.get('ads',[])
if not all(len(a)==7 and all(isinstance(s,str) and s.strip() for s in a) for a in ads):raise ValueError('Нужно семь строк на гипотезу')
search=opt.get('search',[])
rsya=opt.get('rsya',[])
if ads and (search or rsya):raise ValueError('Выберите один формат объявлений')
if ads:
 search=[row[:3] for row in ads]
 rsya=[[row[0],*row[3:]] for row in ads]
for channel,rows,width in [('search',search,3),('rsya',rsya,5)]:
 if not isinstance(rows,list) or not all(isinstance(row,list) and len(row)==width and all(isinstance(s,str) and s.strip() for s in row) for row in rows):
  raise ValueError(f'{channel} требует {width} строк на объявление')
if len(x['names'])!=len(x['sizes']) or not all(n>0 for n in x['sizes']):raise ValueError('Размеры групп')
for title,values in x['data']:
 if len(values)!=len(x['names']) or not all(0<=n<=size  for (n,qs),size in zip(values,x['sizes'])):raise ValueError(title)
payload={**x,'search':search,'rsya':rsya,'heading':opt.get('heading','Гипотезы для рекламы'),'title':opt.get('title','Анализ отзывов'),'label':opt.get('label','Отзывы клиентов'),'note':opt.get('note','Примеры для согласования'),'all':opt.get('all','Все компании')}
if x.get('scope')=='competitors_only':
 payload['title']='Отзывы о конкурентах'
 payload['label']='По основной компании нет текстов отзывов'
 payload['all']='Все конкуренты'
cov=Path(source).parent/'coverage.json'
if cov.exists():
 rows=read(cov)
 periods={(v['source'].get('period_from'),v['source'].get('period_to')) for v in rows if v.get('source')}
 warnings=[v['name'] for v in rows if v.get('source',{}).get('status')=='partial' or v.get('source',{}).get('excluded_unknown_dates')]
 if len(periods)==1 and all(next(iter(periods))):payload['label']+=' · '+' — '.join('.'.join(day.split('-')[::-1]) for day in next(iter(periods)))
 if len(periods)>1:payload['label']+=' · Разные периоды сбора'
 if warnings:payload['label']+=' · Неполный сбор: '+', '.join(warnings)
sc=Path(source).parent/'scope.json'
if sc.exists() and read(sc):payload['label']+=' · Только профильные отзывы'
page=(Path(__file__).resolve().parents[1]/'assets/template.html').read_text('utf8')
Path(target).write_text(page.replace('@@PAYLOAD@@',json.dumps(payload,ensure_ascii=False).replace('<',r'\u003c')),'utf8')
