from unittest import TestCase
from unittest.mock import patch
import sqlite3,json
import campaign_memory as m
import memory_advice as a


class Advice(TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        m.init(self.db)
        m.add(self.db,1,'check:1','дата · Снизить CPL · CPL вырос · private')
        m.add(self.db,2,'goal','чужая заявка')
        self.data=dict(snapshot=a.fingerprint(1,a.evidence(self.db,1)),agree='yes',ref1='yes')

    @patch('audit_model.complete')
    def test_scoped(self,model):
        model.return_value=json.dumps([dict(source=1,why='test',check='<tag>')])
        html=a.advice(self.db,1,self.data)
        self.assertIn('Запись 1',html)
        self.assertIn('&lt;tag&gt;',html)
        self.assertIn('цена заявки выросла',str(model.call_args))
        for word in ('private','чужая','Снизить'):
            self.assertNotIn(word,str(model.call_args))
        model.return_value='[{"source":2}]'
        with self.assertRaises(ValueError):
            a.advice(self.db,1,self.data)

    @patch('audit_model.complete')
    def test_block(self,model):
        for d in [dict(agree=''),dict(ref1=''),dict(snapshot='old'),dict(facts='user@example.ru')]:
            with self.assertRaises(ValueError):
                a.advice(self.db,1,self.data|d)
        model.assert_not_called()

    def test_areas(self):
        for text,expected in [('Новая идея','other'),('Ежемесячный отчёт','reports'),('Анализ конкурентов','market'),('Проверить лендинг','site'),('Лимит расходов','budget'),('Оценка модели','quality')]:
            self.assertEqual(m.classify(text)[0],expected)

    @patch('audit_model.complete',return_value='[{"source":1,"why":"test","check":"CRM"}]')
    def test_paid_replay(self,model):
        data=dict(self.data,ticket='a'*32)
        a.advice(self.db,1,data,once=True)
        self.assertIn('Сохранённый',a.advice(self.db,1,data,once=True))
        with self.assertRaises(ValueError):
            a.advice(self.db,1,dict(data,facts='Другие данные'),once=True)
        model.assert_called_once()

    @patch('audit_model.complete',side_effect=TimeoutError)
    def test_uncertain(self,model):
        data=dict(self.data,ticket='b'*32)
        with self.assertRaises(TimeoutError):
            a.advice(self.db,1,data,once=True)
        self.assertIn('не подтверждён',a.advice(self.db,1,data,once=True))
        model.assert_called_once()
