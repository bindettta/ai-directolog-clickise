import sqlite3
from datetime import date
from unittest import TestCase
from unittest.mock import Mock,patch
from tempfile import TemporaryDirectory
from pathlib import Path
import jury
import weekly_plan as w

BASE=dict(project='<demo>',scope='01',monday='2026-12-21',demand='100 120 200 240',
          ctr='5 5 6',freq='1 2 3',cost='500 500',leads='10 12',cap='60',room='200',quality='yes')


class Weekly(TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        w.init(self.db)

    def test_growth(self):
        self.assertIn('Кандидат',w.plan(BASE)[3][1])
        for bad in [dict(quality=''),dict(leads='10 0'),dict(room='0'),dict(cap='40'),
                    dict(demand='100 80 200 150'),dict(ctr='6 5 4'),dict(cost='500 710')]:
            self.assertNotIn('Кандидат',w.plan(BASE|bad)[3][1])

    def test_indicators(self):
        jobs=w.plan(BASE|dict(ctr='6 5 4'))
        self.assertIn('повторилось',jobs[1][1])
        self.assertIn('Возможна усталость',jobs[2][1])
        self.assertNotIn('Возможна усталость',w.plan(dict(ctr='6 5 4'))[2][1])
        for bad in [dict(freq='0 1 2'),dict(ctr='1 2 101'),dict(leads='2.5 3')]:
            with self.assertRaises(ValueError):
                w.plan(bad)

    def test_progress(self):
        w.save(self.db,BASE)
        task=dict(week='1',task='1',state='Готово')
        with self.assertRaises(ValueError):
            w.save(self.db,task)
        w.save(self.db,task|dict(result='<done>'))
        with self.assertRaises(ValueError):
            w.save(self.db,BASE)
        page=w.page(self.db,date(2026,12,23)).decode()
        self.assertIn('выполнено 1 из 5',page)
        self.assertEqual(page.count('Просрочено'),1)
        self.assertIn('&lt;done&gt;',page)
        self.assertIn('&lt;demo&gt;',page)
        w.save(self.db,BASE|dict(project='other'))
        with self.assertRaises(ValueError):
            w.save(self.db,task|dict(week='2',result='bad'))

    def test_private(self):
        handler=Mock(path='/owner/week',command='GET')
        self.assertTrue(jury.JuryHandler.is_owner_page(handler))
        with TemporaryDirectory() as tmp, patch.object(Path,'home',return_value=Path(tmp)):
            jury.JuryHandler.owner(handler)
            handler.send_error.assert_called_once_with(404)


class Followup(TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        w.init(self.db)
        w.save(self.db,BASE)
        self.db.execute("UPDATE tasks SET state='Готово',result='test' WHERE id=1")

    def compare(self,**changes):
        return w.followup(self.db,BASE['project'],'01','2026-12-28',
                          dict(BASE,cost='500 600',leads='12 13')|changes)

    def test_limit(self):
        self.assertIn('100.00 ₽',self.compare())
        self.assertIn('Остановить рост',self.compare())
        self.assertIn('без прироста',self.compare(leads='12 12'))
        self.assertIn('нет заявок',self.compare(leads='12 0'))

    def test_quality(self):
        self.assertIn('расходятся',self.compare(cost='490 600'))
        self.assertIn('сопоставимость',self.compare(quality=''))
        self.assertIn('Нужны расход',self.compare(leads=''))

    def test_scope_and_render(self):
        self.assertEqual(w.followup(self.db,'other','01','2026-12-28',BASE),'')
        w.save(self.db,dict(BASE,monday='2026-12-28',cost='500 600',leads='12 13'))
        self.assertIn('Контроль недели с 2026-12-21',w.page(self.db,date(2026,12,28)).decode())
