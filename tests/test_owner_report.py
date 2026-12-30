from pathlib import Path
import tempfile,subprocess,sys,json
skill=Path(__file__).resolve().parents[1]/'skills/owner-report-ru'
def test_owner_report():
 with tempfile.TemporaryDirectory() as work:
  out=Path(work)
  def render(data,ok=True):
   src=out/'in.json'
   src.write_text(json.dumps(data),'utf8')
   r=subprocess.run([sys.executable,skill/'scripts/render.py',src,out],capture_output=True)
   assert (r.returncode==0)==ok,r.stderr
  render(json.loads((skill/'assets/example.json').read_text('utf8')))
  ref=(skill/'references/examples.md').read_text('utf8').replace('**','')
  for key in ('week','month'):
   assert (out/(key+'.txt')).read_text('utf8') in ref
  data={'project':'<Пример>','week':{'period':'1–7','spend':14000,'metrics':{'Визиты':3,'Продажи':0,'Оплаты':None}},'url':'https://example.org/stats'}
  render(data)
  txt=(out/'week.txt').read_text('utf8')
  assert '3 по 4 667 ₽' in txt and 'Продажи — 0\n' in txt and 'Оплаты — данных пока нет' in txt
  page=(out/'telegram.html').read_text('utf8')
  assert '&lt;Пример&gt;' in page and 'Условные данные' not in page and 'За месяц' not in page
  render({'project':'Пример','month':{'message':'**Декабрь.** Проверка.'}})
  assert (out/'month.txt').read_text('utf8')=='Декабрь. Проверка.'
  render(dict(data,url='javascript:void(0)'),False)
  data['week']['metrics']['Продажи']=-1
  render(data,False)
if __name__=='__main__':
 test_owner_report()
 print('OK')
