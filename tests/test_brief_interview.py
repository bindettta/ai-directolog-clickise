from pathlib import Path
import tempfile,subprocess,sys,json
script=Path(__file__).resolve().parents[1]/'skills/brief-interview-ru/scripts/interview.py'
def test_dialog():
 with tempfile.TemporaryDirectory() as tmp:
  w=Path(tmp)
  def step(**event):
   f=w/'event.json'
   f.write_text(json.dumps(event),'utf8')
   return json.loads(subprocess.check_output([sys.executable,'-X','utf8',script,w,f],encoding='utf8'))
  assert step()['id']=='offer'
  assert step(action='later')['id']=='geo'
  assert step(action='finish')['status']=='finished'
  assert step(action='resume')['id']=='geo'
  assert step(action='return')['id']=='offer'
  assert step(answers={'offer':'Обучение','business':'Школа'})['id']=='geo'
  assert step(action='later')['id']=='site'
  assert step(action='skip')['id']=='budget'
  assert step(action='preview')['id']=='budget'
  assert step(action='unknown')['id']=='goal'
  assert step(answers={'goal':'Продажи','direct':'Да'})['id']=='history'
  assert step(answers={'history':'Были продажи','direct':'Нет'})['id']=='qual'
  assert 'Были продажи' not in (w/'brief.md').read_text('utf8')
  assert step(action='answer',text='Два условия',include=['logic'])['id']=='logic'
  assert step(action='answer',text='Нужны оба')['id']=='tracking'
  result=step(answers={'tracking':'CRM','check':'Нет данных','restrictions':'Нет','style':'Свободный','media':'Фото','owner':'Маркетолог'})
  assert result=={'status':'deferred','later':['География']},result
  assert step(action='return')['id']=='geo'
  assert step(action='answer',text='Москва')['status']=='ready'
  assert step(action='back')['id']=='geo'
  assert step(action='answer',text='Казань')['status']=='ready'
  assert step(action='finish')['status']=='finished'
  assert step()['status']=='finished'
  assert step(action='edit',id='site')['id']=='site'
  step(action='answer',text='Сайта пока нет')
  out=(w/'brief.md').read_text('utf8')
  assert 'Казань' in out and 'Москва' not in out and 'Сайта пока нет' in out
  assert step(action='finish')['status']=='finished'
if __name__=='__main__':
 test_dialog()
 print('PASS')
