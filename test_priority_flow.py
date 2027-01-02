from contextlib import ExitStack
from datetime import date
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import service_costs as costs
import contest_summary
import test_campaign_checks
import app

class Priority(TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(TemporaryDirectory()))
    def test_expenses(self):
        path=self.root/'usage.db'
        with patch.dict(os.environ,CLICKISE_COST_DB=str(path)):
            costs.finish(costs.begin('image'),{})
            costs.finish(costs.begin('text'),{'usage':{'cost_rub':1.23}})
            self.assertEqual(costs.totals(path),dict(calls=2,unconfirmed=1,rubles='1.23'))
    def test_niches(self):
        rows=[]
        with patch.dict(os.environ,CLICKISE_DATA=str(self.root),CLICKISE_LOGINS='one'):
            for i,niche in enumerate(('ремонт проекторов','аренда каяков','пошив штор')):
                fields=dict(app.jury_sample(),niche=niche,phrases=niche,project='trial'+str(i),account='one',
                            geography='Казань',region='43',brand='#134567',work_seconds='60')
                def build():
                    return json.loads(test_campaign_checks.Rehearsal.post(self,'/export',fields))
                result=build()
                version=result['Контроль передачи']['version']
                self.assertIn('Пакет Поиска для проверки',str(result))
                self.assertIn('Пакет РСЯ для проверки',str(result))
                fields.update(brand='#012345',budget='15000')
                changed=build()
                self.assertNotEqual(version,changed['Контроль передачи']['version'])
                rows.append(dict(niche=niche,version=version,spend=100,results=0,qualified=0,
                    journal=result['Журнал ручной работы'],conclusions='демо'))
        report=contest_summary.summary(rows)
        self.assertFalse(any(r['confirmed'] for r in report))
        self.assertIsNone(report[0]['cost_per_result'])
        self.assertEqual(report[0]['manual_minutes'],1)
    def test_window(self):
        import owner_client, outcome_check
        db,*_=owner_client.connect(self.enterContext(ExitStack()),self.root)
        owner_client.create(db,dict(name='Demo',login='test',campaign='123',goal='sale'))
        db.execute("INSERT INTO recommendations(client,started) VALUES(1,'2027-01-05')")
        (self.root/'aidirectolog-login').write_text('test')
        (self.root/'morning-counters.json').write_text('{"test":{"counter":1,"goal":2}}')
        def check():
            return outcome_check.compare(db,1,dict(day=3,rec=1),date(2027,1,9),self.root,self.root)
        results=[dict(sampled=False,rows=[[123,100,10,8,n]]) for n in (4,2)]
        with patch('campaign_join.read',return_value=results) as read:
            self.assertIn('откат',check())
            self.assertEqual(read.call_args.args[2],[(date(2027,1,2),date(2027,1,4)),(date(2027,1,6),date(2027,1,8))])
            self.assertIn('+100.00%',check())
            for before, after, expected in [
                ((0.1,1),(0.3,3),'не изменилась'),
                ((100,2),(75,3),'-50.00%'),
                ((0,2),(75,3),'Процент изменения не рассчитан'),
                ((100,2),(75,0),'Сравнение цены невозможно'),
                ((100,2),(2.675,1),'цена цели 2.68'),
            ]:
                with self.subTest(before=before,after=after):
                    for report,(cost,hits) in zip(results,(before,after)):
                        report['rows']=[[123,cost,10,8,hits]]
                    self.assertIn(expected,check())
            results[1]['sampled']=True
            with self.assertRaises(ValueError):
                check()

    def test_one_goal_sensitivity(self):
        import outcome_check
        from unittest.mock import Mock
        db=Mock()
        db.execute.return_value.fetchone.return_value=('test','123','2027-01-05')
        (self.root/'aidirectolog-login').write_text('test')
        (self.root/'morning-counters.json').write_text('{"test":{"counter":1,"goal":2}}')
        def check(today):
            return outcome_check.compare(db,1,dict(day=3,rec=1),today,self.root,self.root)
        with patch('campaign_join.read') as read:
            self.assertIn('Дождитесь',check(date(2027,1,8)))
            read.assert_not_called()
            for before,after in [(2,1),(1,2)]:
                read.return_value=[dict(sampled=False,rows=[[123,100,10,8,n]]) for n in (before,after)]
                result=check(date(2027,1,9))
                self.assertIn('Ещё одно достижение',result)
                self.assertNotIn('откат',result)

    def test_image_service(self):
        import owner_creatives
        from io import BytesIO
        from base64 import b64encode
        path=self.root/'usage.db'
        (self.root/'.secrets').mkdir()
        (self.root/'.secrets/clickise-aitunnel').write_text('mock')
        response=dict(usage={'cost_rub':2.41},data=[{'b64_json':b64encode(b'\x89PNG\r\n\x1a\n').decode()}])
        with patch.dict(os.environ,CLICKISE_COST_DB=str(path)),patch.object(Path,'home',return_value=self.root),patch.object(owner_creatives,'urlopen',return_value=BytesIO(json.dumps(response).encode())):
            owner_creatives.generate('gpt-image-2','demo')
        self.assertEqual(costs.totals(path)['rubles'],'2.41')
