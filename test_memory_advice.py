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

    @patch('audit_model.complete')
    def test_follow_history_by_period_and_client(self,model):
        for day,result in [(14,'wait'),(3,'yes'),(7,'no')]:
            m.add(self.db,1,f'follow:1:{day}:{result}','private','resource')
        m.add(self.db,2,'follow:1:14:yes','чужая','resource')
        items=a.evidence(self.db,1)
        self.assertEqual(len(items),2)
        text=items[0][1]
        self.assertLess(text.index('3 дн.'),text.index('7 дн.'))
        self.assertLess(text.index('7 дн.'),text.index('14 дн.'))
        self.assertIn('Оценки расходятся',text)
        self.assertIn('вывод пока открыт',text)
        model.return_value=json.dumps([dict(source=1,why='test',check='test')])
        a.advice(self.db,1,dict(self.data,snapshot=a.fingerprint(1,items)))
        self.assertEqual(model.call_args.args[1],{'источники':{'1':text}})
        self.assertNotIn('private',text)
        self.assertNotIn('14 дн. · гипотеза подтверждена',text)

    def test_separate_decisions(self):
        m.add(self.db,1,'follow:1:3:yes','private','resource')
        m.add(self.db,1,'follow:2:7:no','private','resource')
        items=a.evidence(self.db,1)
        self.assertEqual(len(items),3)
        self.assertNotIn('расходятся',str(items))

    @patch('audit_model.complete')
    def test_limit_survives_cutoff_and_ranks_first(self,model):
        m.add(self.db,1,'check:2','Превышен лимит расходов')
        for i in range(20):
            m.add(self.db,1,f'task:{i}','private')
        items=a.evidence(self.db,1)
        self.assertIn('расход превысил лимит',items[0][1])
        self.assertIn('цена заявки выросла',items[1][1])
        model.return_value=json.dumps([dict(source=i,why='test',check=f'item{i}') for i in (3,2,1)])
        html=a.advice(self.db,1,dict(self.data,snapshot=a.fingerprint(1,items),ref2='yes',ref3='yes'))
        self.assertLess(html.index('item1'),html.index('item2'))
        self.assertLess(html.index('item2'),html.index('item3'))
