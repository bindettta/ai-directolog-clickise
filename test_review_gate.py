import unittest
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from tempfile import TemporaryDirectory
import os
import sqlite3

from projects import Project
from review_gate import review
import price_policy
import test_launch_flow
import jury_demo


class Review(unittest.TestCase):
    def test_scoped(self):
        data=dict(price_policy.settings(dict(price_mode='smart',price_history='hide')),
                  niche='Ремонт',geography='Москва',price_scope='Ремонт | Москва | Стоимость')
        self.assertEqual(price_policy.decision('Стоимость',[],data)[0],'hide')
        data['geography']='Сочи'
        self.assertEqual(price_policy.decision('Стоимость',[],data)[0],'show')

    def test_proof(self):
        f=test_launch_flow.Flow()
        f.setUp()
        self.addCleanup(f.doCleanups)
        data=dict(f.data,branch_name='Центр')
        data['proof']='Подтверждено с условиями | {niche} | {geography} | Центр | клиент | 2099-12-01 | в будни'.format(**data)
        d=f.export(**data)
        self.assertTrue(all('в будни' in ad['Текст'] for ad in d['Варианты объявлений']))
        self.assertIn('в будни',str(d['ТЗ на креативы']))
        for wrong in ('Опровергнуто','Требует уточнения','Подтверждено'):
            with self.assertRaises(ValueError):
                review(dict(data,proof=data['proof'].replace('Подтверждено с условиями',wrong)))
        for key in ['branch_name','niche','geography']:
            with self.assertRaises(ValueError):
                review(dict(data,**{key:'Другое'}))
        with self.assertRaises(ValueError):
            review(dict(data,proof=data['proof'].replace('2099','2000')))

    def test_margin(self):
        v=dict(economy='12000|100|2|500|35|5|2000',baseline='8000|100|2|500|35|6|2000',check_result='сверено')
        self.assertIn('-6000',str(review(v)))
        for cause in ('сайт','звонки','спрос','цели','сезон','задержка','менеджеры','несколько изменений'):
            self.assertIn('отложен',str(review(dict(v,check_result=cause))))
        self.assertIn('отложен',str(review(dict(v,phrases='Ёж',other_terms='еж'))))
        self.assertIn('11700',jury_demo.page('').decode())

    def test_ideas(self):
        _,notes=review(dict(angles='срок|час|звонок\nСрок|день|заказ\nсервис|онлайн|заявка',budget='10000',test_min='6000'))
        self.assertEqual(len(notes),2)
        self.assertIn('резерв',notes[1])

    def test_crash(self):
        with TemporaryDirectory() as d,patch.dict(os.environ,CLICKISE_DATA=d,CLICKISE_LOGINS='one,two,three'):
            for account in ('one','two','three'):
                Project(account,'x').put('v','data',account)
            a=Project('one','x')
            db=sqlite3.connect(a.path)
            db.execute("DELETE FROM artifacts")
            db.close()  # disconnect before commit
            for account in ('one','two','three'):
                self.assertEqual(Project(account,'x').get('v','data'),account)
            def attempt(_):
                try:
                    Project('one','x').reserve('v')
                    return 1
                except ValueError:
                    return 0
            with ThreadPoolExecutor(4) as pool:
                self.assertEqual(sum(pool.map(attempt,range(8))),1)
            self.assertEqual(attempt(None),0)
