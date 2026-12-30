from unittest import TestCase
from priorities import tasks
from test_insights import CHROME
from insights import page
from tempfile import TemporaryDirectory
from pathlib import Path
import subprocess
import unittest


class Priorities(TestCase):
    def test_priority(self):
        before={1:(100,20,100),2:(100,10,40),3:(200,40,120)}
        after={1:(100,10,200),2:(100,0,10),3:(200,20,140)}
        todo=tasks(after,before,350)
        self.assertEqual(len(todo),3)
        self.assertIn('лимит',todo[0])
        self.assertIn('№2',todo[1])
        self.assertIn('№1',todo[2])
        self.assertIn('CTR',todo[2])
        self.assertIn('Цена клика',todo[2])

    def test_missing(self):
        self.assertIn('нет строк',tasks({}, {})[0])
        self.assertIn('Нет строки',tasks({1:(0,0,0)},{2:(10,5,50)})[0])

    @unittest.skipUnless(CHROME,'Chrome required')
    def test_forecast(self):
        js="""<script>
        for(const [k,v] of Object.entries({n0:10000,n1:9000,n2:10,n5:8000,curClicks:100,oldClicks:120,oldLeads:20,nextBudget:12000,goalLeads:15}))
          $(k).value=v;
        const update=()=>$('nextBudget').dispatchEvent(new Event('input',{bubbles:true}));
        update();
        function check(x){if(!x)throw Error('check')}
        check($('todo').firstChild.textContent.includes('исчерпан'));
        check($('todo').textContent.includes('Клик подорожал'));
        check($('todo').textContent.includes('Конверсия'));
        const cards=$('variants').children;
        for(const [i,n,m] of [[0,10,18000],[1,12,15000],[2,15,12000]]){
         check(cards[i].textContent.includes('плане — '+n));
         check(cards[i].textContent.includes('цели — '+m));
        }
        $('n2').value=0;update();check(!cards.length);
        $('period').selectedIndex=1;$('period').dispatchEvent(new Event('change'));
        check(!$('oldLeads').value&&!$('nextBudget').value);
        fillStats([{dates:'today',cost:'5',clicks:20},{cost:'4',clicks:11}]);
        check($('curClicks').value==='20'&&$('oldClicks').value==='11'&&!cards.length);
        document.body.textContent='PASS'
        </script>"""
        with TemporaryDirectory() as tmp:
            file=Path(tmp)/'demo.html'
            file.write_text(page(True).decode().replace('</html>',js+'</html>'))
            result=subprocess.check_output([CHROME,'--headless','--dump-dom',file.as_uri()],timeout=15)
            self.assertTrue(b'<body>PASS' in result)
