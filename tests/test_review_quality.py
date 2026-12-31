from pathlib import Path
import tempfile,sys,json,subprocess
root=Path(__file__).resolve().parents[1]
src=root/'skills/review-batch-ru/scripts'
sys.path.insert(0,str(src))
import quality as q

def test_cycles():
 for n in (0,1,2):
  with tempfile.TemporaryDirectory() as td:
   w=Path(td)
   q.save(w/'raw.json',[{'date':'01','stars':1,'text':'Невнимательный персонал'},{'date':'02','stars':1,'text':'Невнимательный персонал'},{'stars':5,'text':'Уютно'}])
   subprocess.run([sys.executable,src/'batch.py','prepare',w,'Курс='+str(w/'raw.json')],check=True,stdout=subprocess.DEVNULL)
   events=[]
   def call(role,prompt,data):
    if 'Перепроверь подозрительные' in prompt:
     assert role=='cheap' and events==['cheap']
     return {k:v['before'] for k,v in data['items'].items()}
    events.append(role)
    if role=='cheap':
     answer={}
     for k,v in data['items'].items():
      if len(events)>1:
       assert v['text']!='Уютно'
       assert v['feedback']==[['знак','исправить '+str(events.count('cheap')-1)]]
      minus=v['text']!='Уютно' and events.count('cheap')>n
      answer[k]=[['-' if minus else '+','Сервис',v['text']]]
     return answer
    assert role=='expert'
    i=events.count('expert')
    assert i<=2 and data['organizations'][0]['reviews']==3
    if i>n:return {'issues':[]}
    assert data['counts']['low_no_negative']==1
    where={'group':'low_no_negative'} if i==1 else {'ids':[k for k,v in data['examples'].items() if v['stars']==[1]]}
    return {'issues':[dict(where,problem='знак',fix='исправить '+str(i))]}
   final=q.pipeline(w,'cheap','expert',call)
   assert events==[['cheap','expert'],['cheap','expert','cheap','expert'],['cheap','expert','cheap','expert','cheap']][n]
   assert final['revisions']==n and final['checks']==min(n+1,2)
   assert final['status']==('final_after_second_revision' if n==2 else 'accepted')
   assert (w/final['report']).is_file()
   assert q.read(w/'quality/final/stats.json')['data'][1][1][0][0]==2
   assert q.pipeline(w,'cheap','expert',lambda *a:1/0)==final
   print(n,events,final['status'])
def test_stop():
 with tempfile.TemporaryDirectory() as td:
  w=Path(td)
  q.save(w/'status.json',{'scope':'no_reviews'})
  assert q.pipeline(w,'a','b',lambda *a:1/0)['status']=='no_reviews'
  q.save(w/'status.json',{'scope':'ready'})
  q.save(w/'index.json',[['x'],[['k']],{'k':'ok'},[]])
  q.save(w/'cache.json',{'k':[]})
  try:q.pipeline(w,'a','b',lambda *a:{'issues':[{'ids':['k']}]})
  except ValueError:pass
  else:raise AssertionError()
  assert not (w/'quality/final/report.html').exists()
if __name__=='__main__':
 test_cycles();test_stop()
