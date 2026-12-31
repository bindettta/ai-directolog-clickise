import json
import shutil
import subprocess
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch
from io import BytesIO

import insights
import owner_insights
from review_import import read_file, offers

CHROME = shutil.which('chrome') or shutil.which(str(Path.home()/'bin/chrome'))


class ImportTest(unittest.TestCase):
    def test_batch(self):
        item = dict(name='A', branch='1', status='partial', excluded_unknown_dates=3,
                    reviews=[dict(text='OK',id=1,stars=4),dict(text='copy',id=1)])
        file = dict(schema='reviews-batch/1', organizations=[item,dict(item,branch='2')])
        data = read_file(json.dumps(file).encode(),'json','')
        self.assertEqual([x[0] for x in data['rows']],['A · 1','A · 2'])
        self.assertIn('неполная',data['notes'][0])
        self.assertIn('при сборе 3',data['notes'][0])
        self.assertEqual(len(read_file(json.dumps(item).encode(),'json','')['rows']),1)

    def test_branch_ids_are_local(self):
        for columns in [('Компания','Филиал'), ('Филиал','Компания')]:
            lines = [','.join((*columns,'ID отзыва','Отзыв'))]
            for company, branch in [('А','Центр'),('А','Центр'),('А','Юг'),('Б','Юг')]:
                values = {'Компания':company,'Филиал':branch}
                lines.append(','.join([values[k] for k in columns]+['1','Хорошо']))
            data = read_file('\n'.join(lines).encode(),'csv','')
            self.assertEqual([r[0] for r in data['rows']], ['А · Центр','А · Юг','Б · Юг'])
            self.assertIn('повторных ID 1',data['notes'][0])

    def test_excel(self):
        from review_import import ROOT
        import sys
        for path in (ROOT/'.venv/lib').glob('python*/site-packages'):
            sys.path.append(str(path))
        try:
            import openpyxl
        except ImportError:
            self.skipTest("Install requirements-reviews.txt for XLSX")
        import datetime
        book=openpyxl.Workbook()
        tab=book.create_sheet('Второй')
        tab.append(['Мнение','Дата','Оценка','Автор'])
        for i in [1,2]:
            tab.append(['Хорошо',datetime.date(2026,12,i),i+3,'Клиент '+str(i)])
        tab.append([None,None,5,'Пусто'])
        f=BytesIO()
        book.save(f)
        with self.assertRaises(SystemExit):
            read_file(f.getvalue(),'xlsx','А')
        data=read_file(f.getvalue(),'xlsx','А','Второй','Мнение')
        self.assertEqual(data['rows'],[['А','4','Хорошо','2026-12-01'],['А','5','Хорошо','2026-12-02']])
        self.assertIn('без текста 1',data['notes'][0])
        self.assertNotIn('Клиент',str(data))

    def test_claims(self):
        with self.assertRaises(ValueError):
            offers.check_claims('Ремонт за 1 час. Скидка 50%', 'Принимаем велосипеды на ремонт')
        with self.assertRaises(ValueError):
            offers.check_claims('Отдых без лишнего шума', 'У каждого дома отдельная терраса')
        offers.check_claims('Скидка 15%', 'Есть скидка 15 %')
        with patch.object(owner_insights.audit_model,'complete',return_value=json.dumps([
            dict(theme='ремонт',reason='долго',ids=[1],search='за 1 час',network='скидка 50%',visual='вело',verify='условия')])):
            data=owner_insights.reviews(dict(rows=['Долго'],product='Велосипеды',brief='Принимаем на ремонт'))
        self.assertNotIn('50%',str(data))
        self.assertIn('Скрыто',str(data))

    @unittest.skipUnless(CHROME,'Chrome required')
    def test_upload_browser(self):
        script=r"""<script>
        (async()=>{
        $('source').selectedIndex=1;$('source').onchange();$('product').value='Ремонт';
        const files=new DataTransfer();
        files.items.add(new File(['Компания;Отзыв;Оценка\nА;Цена;5\nА;Цена;5\nБ;Срок;2\nА;Цена;'], 'demo.csv'));
        $('reviewFile').files=files.files;
        await $('reviewLoad').onclick();
        if(model.sizes.join(',')!=='3,1'||sampleReviews().length!==1||!$('info').innerText.includes('без оценки 1'))return;
        if(!sampleReviews()[0].includes('без оценки'))return;
        const old=model.rows;
        model.rows=Array.from({length:200},(_,i)=>['А','5','Хорошо '+i]);
        model.rows.push(['А','1','Особое мнение'],['Б','1','Другой филиал']);
        const sample=sampleReviews();
        if(sample.length!==60||!sample.some(x=>x.includes('Особое мнение'))||sample.some(x=>x.includes('Другой филиал')))return;
        model.rows=old;
        const report=reviewReport();
        if(!report.includes('Данные выгрузки')||report.includes('@@PAYLOAD@@')||!report.includes('const cfg='))return;
        let saved=false;
        HTMLAnchorElement.prototype.click=function(){saved=this.download==='reviews.html'};
        $('reviewDownload').click();
        const frame=document.createElement('iframe');
        frame.onload=()=>{
          const d=frame.contentDocument;
          if(saved&&d.querySelectorAll('#tabs button').length===3&&d.getElementById('period').textContent.includes('4'))
             document.body.textContent='UPLOAD_OK';
        };
        frame.srcdoc=report;document.body.append(frame);
        })()</script>"""
        class Web(BaseHTTPRequestHandler):
            def reply(self, body, status=200):
                self.send_response(status)
                self.send_header('Content-Type','text/html; charset=utf-8')
                self.end_headers()
                self.wfile.write(body)
            def do_GET(self):
                self.reply(insights.page(True).replace(b'</html>',script.encode()+b'</html>') if self.path=='/' else b'')
            def do_POST(self):
                owner_insights.handle(self,None)
            def log_message(self,*args):pass
        with HTTPServer(('127.0.0.1',0),Web) as server:
            threading.Thread(target=server.serve_forever,daemon=True).start()
            try:
                html=subprocess.check_output([CHROME,'--headless','--virtual-time-budget=4000','--dump-dom',
                    f'http://127.0.0.1:{server.server_port}/#reviews'],timeout=20)
                self.assertTrue(b'<body>UPLOAD_OK' in html)
            finally:
                server.shutdown()
