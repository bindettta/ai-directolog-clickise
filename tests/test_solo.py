from pathlib import Path
import tempfile,sys,subprocess
src=Path(__file__).resolve().parents[1]/'skills/review-batch-ru/scripts'
sys.path.insert(0,str(src))
import quality as q,focus
assert focus.excerpts(['цены демократичные','Очень низкие цены','Цены очень низкие'])==['Очень низкие цены']
with tempfile.TemporaryDirectory() as td:
 w=Path(td)
 a='После All-on-6 всегда были на связи'
 b='Стоматолог подробно объяснил всё лечение'
 q.save(w/'data.json',dict(reviews=[dict(text=v) for v in [a,b+'. Быстро сделал МРТ','Психотерапевт опоздал','Хорошая клиника']],status='partial',period_from='2026-06-30',period_to='2026-12-30'))
 subprocess.run([sys.executable,src/'batch.py','prepare',w,'Клиника='+str(w/'data.json')],check=True,stdout=subprocess.DEVNULL)
 events=[]
 for i in range(6):
  try:
   result=q.pipeline(w,'@local',None,context={'field':'Стоматология','target':['All-on-6']})
   break
  except SystemExit:
   job=q.read(w/'quality/next.json');d=job['data'];events.append(job['task'])
   if 'texts' in d:
    r={k:(['target',['*']] if v==a else ['field',[b]] if v.startswith(b) else ['other',[]] if 'Психо' in v else ['unsure',[]]) for k,v in d['texts'].items()}
   else:
    r={k:[['+','Забота и понятные объяснения',v['text']]] for k,v in d['items'].items()}
   q.save(w/'quality'/job['answer'],r)
 assert result['status']=='self_checked' and result['checks']==0
 html=(w/result['report']).read_text('utf8')
 assert 'Неполный сбор' in html and 'МРТ' not in html and a in html and b in html and '30.06.2026' in html
 assert q.read(w/'quality/final/stats.json')['sizes']==[2]
 assert len(q.read(w/'quality/deep-review.json'))==1
 print(events)
