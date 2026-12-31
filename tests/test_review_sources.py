from pathlib import Path
import tempfile,sys,json,subprocess,os
from unittest.mock import patch,MagicMock
root=Path(__file__).resolve().parents[1]
src=root/'skills/review-batch-ru/scripts'
sys.path.insert(0,str(src))
import review_sources as rs

def test_sources():
 with tempfile.TemporaryDirectory() as td,patch.dict(os.environ,REVIEW_SHEETS_TOKEN=''):
  w=Path(td)
  def prep(*args,code=0):
   r=subprocess.run([sys.executable,'-X','utf8',src/'batch.py','prepare',w,*args],capture_output=True,encoding='utf8')
   assert r.returncode==code,(r.stdout,r.stderr)
  def read(name):return json.loads((w/name).read_text('utf8'))
  csv=w/'курс.csv'
  csv.write_text('Имя;Отзыв;Ответ менеджера\nИван;"Удобно,\nно поздно";Спасибо\n','utf-8-sig')
  prep('Курс=--none','Другой='+str(csv))
  assert read('status.json')['scope']=='competitors_only'
  assert list(read('index.json')[2].values())==['Удобно,\nно поздно']
  key=next(iter(read('index.json')[2]))
  (w/'answers/1.json').write_text(json.dumps({key:[['+','Удобство','Удобно']]}))
  subprocess.run([sys.executable,src/'batch.py','merge',w],check=True)
  subprocess.run([sys.executable,root/'skills/review-report-ru/scripts/render.py',w/'stats.json',w/'report.html'],check=True)
  assert 'Отзывы о конкурентах' in (w/'report.html').read_text('utf8')
  prep('Курс=--none')
  assert read('status.json')['scope']=='no_reviews' and not (w/'stats.json').exists() and not (w/'report.html').exists()
  csv.write_text('Отзыв;Телефон\n;123\n','utf8')
  prep('Курс='+str(csv))
  assert read('status.json')['scope']=='no_reviews'
  csv.write_text('Имя;Телефон\nИван;123\n','utf8')
  prep('Курс='+str(csv),code=1)
  assert not (w/'status.json').exists()
  assert rs.table([['Анкета'],['Достоинства курса'],['Хорошо']], 'Достоинства курса')==[{'text':'Хорошо'}]
  with patch.object(rs,'build_opener') as op:
   r=op.return_value.open.return_value.__enter__.return_value
   r.read.return_value='Отзыв,Почта\nНравится,test@example.org'.encode()
   assert rs.load('https://docs.google.com/spreadsheets/d/demo/edit#gid=125')==[{'text':'Нравится'}]
   assert op.return_value.open.call_args.args[0].endswith('&gid=125')
   r.headers.get_content_type.return_value='text/html'
   try:rs.load('https://docs.google.com/spreadsheets/d/demo/edit')
   except SystemExit:pass
   else:raise AssertionError()
  with patch.dict(os.environ,REVIEW_SHEETS_TOKEN='dummy'),patch.object(rs,'build_opener') as op:
   r=op.return_value.open.return_value.__enter__.return_value
   r.read.side_effect=[json.dumps({'sheets':[{'properties':{'title':'Лист','sheetId':0}},{'properties':{'title':'Курс','sheetId':11}}]}).encode(),json.dumps({'values':[['Отзыв'],['Удобно']]}).encode()]
   assert rs.load('https://docs.google.com/spreadsheets/d/demo/edit?gid=11')==[{'text':'Удобно'}]
   req=op.return_value.open.call_args.args[0]
   assert req.host=='sheets.googleapis.com' and req.get_header('Authorization')=='Bearer dummy' and 'dummy' not in req.full_url
  try:import openpyxl
  except ImportError:print('XLSX skipped');return
  x=w/'Книга.xlsx';book=openpyxl.Workbook();sheet=book.create_sheet('Ученики')
  sheet.append(['Контакт','Текст отзыва']);sheet.append(['123','Понятно']);book.save(x)
  with patch.dict(os.environ,REVIEW_SHEET='Ученики'):
   prep('Курс='+str(x))
   assert list(read('index.json')[2].values())==['Понятно']
  print('XLSX OK')

if __name__=='__main__':
 test_sources()
 print('OK')