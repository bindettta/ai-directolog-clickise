from unittest import TestCase
from unittest.mock import patch
import sqlite3
import campaign_memory as m
import memory_advice as a
import decision_math as d

CASE=dict(before='8400',previous='12',spend='10500',current='10',limit='9000',pending='1')


class Math(TestCase):
    def test_case(self):
        text=' '.join(d.calculate(CASE))
        for value in ('1500.00 ₽','+16.7%','+50.0%','954.55','875.00','15 заявок, ещё 5'):
            self.assertIn(value,text)

    def test_boundaries(self):
        text=' '.join(d.calculate(dict(CASE,previous='0',current='0',limit='0',pending='0')))
        self.assertIn('не определена',text)
        self.assertNotIn('+1 даст',text)
        with self.assertRaises(ValueError):
            d.calculate(dict(CASE,current='1.3'))
        self.assertIn('ещё 1',' '.join(d.calculate(dict(CASE,spend='7000,01'))))

    @patch('audit_model.complete',return_value='[{"source":2,"why":"test","check":"CRM"}]')
    def test_source(self,model):
        db=sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        m.init(db)
        m.add(db,1,'goal','Снизить CPL')
        data=dict(CASE,snapshot=a.fingerprint(1,a.evidence(db,1)),ref1='yes',agree='yes',ticket='a'*32)
        self.assertIn('Проверенные расчёты',a.advice(db,1,data,once=True))
        self.assertIn('1500.00',str(model.call_args))
        with self.assertRaises(ValueError):
            a.advice(db,1,dict(data,spend='8000'),once=True)
        model.assert_called_once()

    def test_economics(self):
        data=dict(CASE,revenue='42000',variable='27000',other='1500')
        text=' '.join(d.calculate(data))
        for expected in ('3000.00 ₽','ROMI 25.00%','ДРР по Директу 25.00%','35.71%'):
            self.assertIn(expected,text)
        with self.assertRaises(ValueError):
            d.calculate(dict(data,variable=''))
        self.assertIn('ROMI не определено',' '.join(d.calculate(dict(data,revenue='0',spend='0',other='0'))))
        self.assertIn('ROMI -100.00%',' '.join(d.calculate(dict(data,revenue='0',variable='0'))))

    def test_demo(self):
        import app
        self.assertIn('ROMI 25.00%',app.jury_example())

    def test_checks(self):
        from owner_dashboard import account_audit
        rows={1:dict(Name='<name>',State='ON'),2:dict(Name='Demo',State='ON')}
        text=account_audit(rows,{1:(100,0,50)}, {})
        self.assertIn('нет строки',text)
        self.assertIn('модель оплаты',text)
        self.assertNotIn('<name>',text)
