from datetime import date
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch,Mock
from tempfile import TemporaryDirectory
import json
import sqlite3
import owner_center as center
import weekly_plan
import jury


class Center(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.enterContext(patch.object(Path,'home',return_value=self.root))

    def db(self,name):
        db=sqlite3.connect(self.root/(name+'.sqlite3'))
        self.addCleanup(db.close)
        return db

    def page(self):
        return center.page(self.root,date(2026,12,30)).decode()

    def test_empty(self):
        self.assertIn('Создать первый план',self.page())
        self.assertFalse(list(self.root.iterdir()))

    def test_summary(self):
        db=self.db('weekly')
        weekly_plan.init(db)
        weekly_plan.save(db,dict(project='<demo>',scope='01',monday='2026-12-28'))
        db.commit()
        db=self.db('history')
        db.executescript('CREATE TABLE plans(id,body); CREATE TABLE observations(plan,body,verdict);')
        db.execute('INSERT INTO plans VALUES(1,?)',(json.dumps(dict(project='<demo>',campaign='01',start='2026-12-01',change='test',budget='150')),))
        db.executemany('INSERT INTO observations VALUES(1,?,?)',[(json.dumps(dict(cost=x)),str(x)) for x in (100,200)])
        db.commit()
        db=self.db('reviews')
        db.executescript("CREATE TABLE reviews(project,model,advice,grade,reason);INSERT INTO reviews VALUES('Beta','test','<script>','Опасно','why');")
        db=self.db('deliveries')
        db.executescript("CREATE TABLE deliveries(login,day,status);INSERT INTO deliveries VALUES('client','2026-12-29','uncertain');")
        html=self.page()
        for value in ('Проекты<b>2','Просрочено<b>2','расход 200.00','сверить доставку','Опасных советов<b>1','&lt;demo&gt;'):
            self.assertIn(value,html)
        for value in ('<script>','расход 100.00','<demo>'):
            self.assertNotIn(value,html)

    def test_unavailable(self):
        self.db('weekly')
        self.assertIn('Итоги неполные',self.page())

    def test_access(self):
        h=Mock(path='/owner/center',command='GET')
        self.assertTrue(jury.JuryHandler.is_owner_page(h))
        jury.JuryHandler.owner(h)
        h.send_error.assert_called_once_with(404)
