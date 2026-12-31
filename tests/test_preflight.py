from pathlib import Path
import tempfile,sys,subprocess
src=Path(__file__).resolve().parents[1]/'skills/review-batch-ru/scripts'
sys.path.insert(0,str(src))
import quality as q
def test_preflight():
 with tempfile.TemporaryDirectory() as td:
  w=Path(td)
  raw=w/'file.json'
  tx='Невнимательное отношение к людям, все на потоке'
  q.save(raw,{'schema':'reviews-batch/1','organizations':[{'name':'А','reviews':[{'text':tx,'stars':1,'date':'2026-03-05'},{'text':tx,'stars':1,'date':'2026-03-06'}]}]})
  subprocess.run([sys.executable,src/'batch.py','prepare',w,'Б=--none','--batch='+str(raw)],check=True,stdout=subprocess.DEVNULL)
  ctx={'niche':'dental','marketing':True,'brief':'Тест','site':'Описание тестовой услуги','sources_checked':True}
  events=[]
  def call(model,prompt,data):
   events.append(model)
   if 'items' in data:
    return {k:[['-' if v['feedback'] else '+','Отношение',tx]] for k,v in data['items'].items()}
   if 'counts' in data:
    assert not data['counts'].get('low_no_negative')
    return {'issues':[]}
   return {'motives':{x['topic']:'Проверено' for x in data['top']},'search':[['Тема','Заголовок','Текст']],'rsya':[],'evidence':{'search':[dict(topic='Отношение',service='услуга',benefit='выгода',facts=[['site','Описание тестовой услуги']])]}}
  res=q.pipeline(w,'worker','expert',call,context=ctx)
  assert events==['worker','worker','expert','expert'] and res['checks']==1
  assert q.read(w/'quality/final/stats.json')['sizes']==[2]
  assert 'Заголовок' in (w/res['report']).read_text('utf8')
  w=w/'none';w.mkdir();q.save(w/'status.json',{'scope':'no_reviews'})
  assert q.pipeline(w,'worker','expert',call,context=ctx)['checks']==0
  assert (w/'quality/ideas.json').exists()
  print('Self-check, combined input, marketing, empty input OK')
if __name__=='__main__':test_preflight()
