import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from insights import page

CHROME = shutil.which('chrome') or shutil.which(str(Path.home() / 'bin' / 'chrome'))


class Insights(unittest.TestCase):
    @unittest.skipUnless(CHROME, 'Chrome required')
    def test_browser(self):
        checks = """<script>
        function check(x){if(!x)throw Error('check')}
        check($('out').value.includes('60 по 800'));
        $('period').selectedIndex=1;$('period').onchange();
        check($('out').value.includes('48 по 4') && $('out').value.includes('+8'));
        check($('topics').querySelectorAll('details').length===24);
        check($('ideas').querySelectorAll('article').length===9);
        $('empty').click();$('n0').value='0';$('n2').value='0';generate();
        check(!$('out').value.includes('NaN') && $('out').value.includes('нет данных'));
        $('product').value='Ремонт';$('raw').value='А|2|Цена <img> цена\\nА|3|Сроки\\nБ|5|Мастер';
        $('run').click();
        check(!$('topics').querySelector('img') && $('topics').textContent.includes('1 из 2'));
        check($('ideas').textContent.includes('Цена <img>'));
        document.body.textContent='PASS';
        </script>"""
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / "check.html"
            p.write_text(page().decode().replace('</html>', checks + '</html>'))
            output = subprocess.check_output([CHROME,'--headless','--dump-dom',p.as_uri()],timeout=15)
            self.assertIn(b'<body>PASS', output[:4000])

    @unittest.skipUnless(CHROME, 'Chrome required')
    def test_owner(self):
        checks = """<script>
        (async()=>{
        window.confirm=()=>true;
        const row={dates:'week',cost:'40',clicks:2,views:6,cpc:20,site:'VISITS'};
        window.fetch=async (url,options)=>{
         const data=JSON.parse(options.body);
         const result=data.action==='stats'?[row,row]:data.action==='report'?'SUMMARY':
           [[data.rows.join(','),'theme','SEARCH','NETWORK','visual','check',['quote']]];
         return {ok:true,json:async()=>result}
        };
        const wait=()=>new Promise(resolve=>setTimeout(resolve,10));
        const original=window.fetch;
        const site=(n,h)=>({dates:'week',items:[],totals:[n,1,1,1,1,h,1]});
        window.fetch=async()=>({ok:true,json:async()=>[site(321,1),site(211,3)]});
        $('metCounter').add(new Option('Demo · 11','11'));
        $('metGoal').add(new Option('Form · 12','12'));
        $('metRun').disabled=false;$('metRun').click();await wait();
        if(!$('siteSummary').value.includes('211 → 321')||!$('siteSummary').value.includes('достижений меньше'))return;
        window.fetch=original;
        $('fetchStats').click();await wait();
        if(!$('out').value.includes('VISITS')||$('n2').value!=='')return;
        $('project').value='Demo';generate();$('explain').click();await wait();
        if(!$('out').value.includes('SUMMARY'))return;
        $('source').selectedIndex=1;$('source').onchange();
        $('product').value='test';$('raw').value='A|2|slow\\nB|5|secret';
        $('run').click();$('brief').value='brief';$('think').click();await wait();
        const t=$('answers').textContent;
        if(t.includes('SEARCH')&&t.includes('slow')&&!t.includes('secret'))document.body.textContent='PASS';
        })()
        </script>"""
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / "check.html"
            p.write_text(page(owner=True).decode().replace('</html>', checks + '</html>'))
            output = subprocess.check_output([CHROME,'--headless','--virtual-time-budget=1500','--dump-dom',p.as_uri()],timeout=15)
            self.assertTrue(b'<body>PASS' in output)
