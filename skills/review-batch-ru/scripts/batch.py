"""Python 3.9+. prepare WORK Name=file.json ... | merge WORK"""
import sys,json,hashlib,re
from pathlib import Path
from review_sources import load
import focus
def read(p):return json.loads(Path(p).read_text('utf-8-sig'))
def dump(p,v):p.write_text(json.dumps(v,ensure_ascii=False,separators=(',',':')),'utf8')
def check(ok,x):
 if not ok:raise SystemExit('Проверьте '+str(x))
mode,folder,*args=sys.argv[1:]
w=Path(folder);w.mkdir(parents=True,exist_ok=True)
src=w/'index.json';cache=w/'cache.json'
known=read(cache) if cache.exists() else {}
if mode=='prepare':
 for f in ['index.json','status.json','stats.json','audit.json','report.html']:
  old=w/f
  if old.exists():old.rename(w/(f+'.previous-'+__import__('uuid').uuid4().hex))
 stars={};names=[];groups=[];texts={};flags=set();empty=0;seen=set()
 absent=[];requested=[]
 accounting=[];sources=[]
 for arg in args:
  name,path=arg.split('=',1)
  if name!='--batch':
   sources.append((name,path,None));continue
  obj=read(path)
  check(obj.get('schema')=='reviews-batch/1','формат выгрузки')
  for org in obj['organizations']:
   title=org['name'].strip()
   if any(title==nm for nm,_,_ in sources):
    title+=' · '+str(org.get('address') or org.get('branch'))
   sources.append((title,path,org))
 for name,path,org in sources:
  check(name.strip() and name not in requested,name);requested.append(name)
  if path=='--none':absent.append(name);continue
  if org is None and path.lower().endswith('.json') and '://' not in path:
   obj=read(path)
   if isinstance(obj,dict) and 'reviews' in obj:org=obj
  rows=org['reviews'] if org else load(path)
  if org:rows=[{'text':v} if isinstance(v,str) else v for v in rows]
  empty0=empty;dates=[];short=0
  ref=path if '://' in path else Path(path).resolve()
  if org:ref=(ref,str(org.get('branch',name)))
  check(ref not in seen,'повтор источника');seen.add(ref);group=[];ids=set()
  for row in rows:
   t=(row.get('text') or '').strip()
   if not t:empty+=1;continue
   key=hashlib.sha256(t.encode()).hexdigest()[:16]
   ident=('id',str(row['id'])) if row.get('id') else ('row',len(group))
   if ident in ids:
    if len(t)<35:short+=1
    continue
   date=str(row.get('date') or '')[:10]
   if re.fullmatch(r'\d{4}-\d{2}-\d{2}',date):dates.append(date)
   ids.add(ident);texts[key]=t;group.append(key)
   if str(row.get('stars')) in ('1','2','3','4','5'):
    value=int(row['stars'])
    if value not in stars.setdefault(key,[]):stars[key].append(value)
   if row.get('possibly_truncated') or t.endswith(('…','...')):flags.add(key)
  lost=len(rows)-len(group)
  accounting.append(dict(name=name,received=len(rows),used=len(group),empty=empty-empty0,duplicates=lost-(empty-empty0),short_duplicates=short,
   check_loss=bool(lost and (lost>=50 or lost>=len(rows)*.05)),oldest=min(dates,default=None),newest=max(dates,default=None),unknown=len(group)-len(dates),
   source={k:org[k] for k in ('period_from','period_to','period_months','stop_reason','status','excluded_unknown_dates','listed_reviews') if org and k in org}))
  if not group:absent.append(name);continue
  names.append(name);groups.append(group)
 dump(w/'coverage.json',accounting)
 check(requested,'входные файлы')
 state='no_reviews' if not names else 'competitors_only' if requested[0] in absent else 'ready'
 dump(w/'status.json',dict(scope=state,main=requested[0],without_reviews=absent,included=names))
 if absent:print('Нет текстов отзывов:',', '.join(absent))
 if state=='no_reviews':
  print('Пропустить анализ отзывов. Продолжить по брифу и доступным материалам.');sys.exit(0)
 if state=='competitors_only':print('Только конкуренты. Не переносить их опыт на основную компанию.')
 dump(w/'stars.json',stars)
 dump(src,[names,groups,texts,sorted(flags)])
 print('По организациям',list(map(len,groups)),'без текста',empty,'проверить окончания',len(flags))
elif mode=='merge':
 names,groups,texts,flags=read(src)
 for path in sorted((w/'answers').glob('*.json')):
  for key,labels in read(path).items():
   if key not in texts:continue
   check(type(labels)==list,key)
   for label in labels:
    check(isinstance(label,list) and len(label)==3,label)
    sign,topic,q=label
    check(sign in ('+','-') and topic.strip() and q.strip() and q in texts[key],(key,label))
   known[key]=labels
 dump(cache,known)
else:raise SystemExit(__doc__)
missing=[k for k in texts if k not in known]
(w/'answers').mkdir(exist_ok=True)
if missing:
 for old in ['stats.json','audit.json']:
  if (w/old).exists():(w/old).rename(w/(old+'.previous-'+__import__('uuid').uuid4().hex))
 dest=w/('tasks-'+hashlib.sha256(''.join(missing).encode()).hexdigest()[:10]);dest.mkdir(exist_ok=True)
 n=0;batch={};size=0
 for k in missing:
  if batch and (len(batch)>=35 or size+len(texts[k])>11000):
   n+=1;dump(dest/f'{n:04}.json',batch);batch={};size=0
  batch[k]=texts[k];size+=len(texts[k])
 if batch:n+=1;dump(dest/f'{n:04}.json',batch)
 print('Осталось текстов',len(missing),'партий',n,dest)
 if mode=='merge':raise SystemExit(2)
else:
 data=[];audit=[]
 for k in texts:known[k]=focus.normalize(known[k])

 for sign in '+-':
  topics=sorted({t for k in texts for s,t,q in known[k] if s==sign})
  for t in topics:
   vals=[]
   for i,g in enumerate(groups):
    quotes={};count=0
    for k in g:
     hits=[q for s,u,q in known[k] if (s,u)==(sign,t)]
     if hits:
      count+=1;audit.append([i,k,sign,t,hits])
      for q in hits:quotes.setdefault(re.sub(r'\W','',q.casefold()),q)
    vals.append([count,focus.excerpts(quotes.values())])
   data.append([t,vals])
  if sign=='+':split=len(data)
 if (w/'scope.json').exists() and read(w/'scope.json'):
  pos,neg=data[:split],data[split:]
  pos,neg=([v for v in group if sum(n for n,qs in v[1])>=2] for group in (pos,neg))
  data=pos+neg;split=len(pos)
 dump(w/'audit.json',audit)
 dump(w/'stats.json',dict(scope=read(w/'status.json')['scope'] if (w/'status.json').exists() else 'ready',names=names,sizes=list(map(len,groups)),split=split,data=data))
 print('Готово',w/'stats.json')
