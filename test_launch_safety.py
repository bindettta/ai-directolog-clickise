from datetime import datetime
import os
from unittest import TestCase
from unittest.mock import patch
from zoneinfo import ZoneInfo
import launch_safety as ls
import moderation as m
import test_launch_flow

class Safety(TestCase):
    def setUp(self):
        flow=test_launch_flow.Flow()
        flow.setUp()
        self.addCleanup(flow.doCleanups)
        flow.inspection()
        self.s,self.api,self.item=flow.store,flow.api,flow.item
        self.enterContext(patch.dict(os.environ,CLICKISE_ACTIVATION_LOGIN='one',REPORT_CURRENCY='RUB'))
        self.today=datetime.now(ZoneInfo('Europe/Moscow')).date()
        self.s.put('current','control',dict(version='v',status='Согласовано',limit=6000))
        self.values=dict(account='one',project='audit',campaign_id='7',confirm='sample',version='v',cap='6000')
        m.submit(dict(self.values,operation='arm'))
        self.stats=self.enterContext(patch('performance.campaign_stats',return_value={7:(10,1,100)}))
        self.guard()
        flow.row.update(Status='ACCEPTED',StartDate=str(self.today),DailyBudget={'Amount':500000000})
        flow.reads[-1]['Ads'][0]['Status']='ACCEPTED'
        self.rows=flow.reads[1:]
        self.api.http.post.reset_mock()

    def guard(self):
        return m.guard(self.s,self.api,self.item,'mock',self.today)

    def check(self):
        self.api.http.post.side_effect=[{'result':r} for r in self.rows]
        self.assertIn('Подтверждаю запуск',ls.prepare(self.s,self.api,self.item))
        return self.s.get('current','launch_check_7')[0]

    def commit(self,nonce,timeout=False):
        self.api.http.post.side_effect=[{'result':r} for r in self.rows]+[
            TimeoutError() if timeout else {'result':{'ResumeResults':[{'Id':7}]}},
            {'result':{'Campaigns':[dict(self.rows[0]['Campaigns'][0],State='ON')]}}]
        return ls.prepare(self.s,self.api,self.item,nonce,commit=True)

    def test_confirm(self):
        self.assertIn('включение',self.commit(self.check()))
        with self.assertRaises(ValueError):
            self.commit(self.check())

    def test_uncertain(self):
        with self.assertRaises(TimeoutError):
            self.commit(self.check(),True)
        with self.assertRaises(ValueError):
            self.commit(self.check())
        self.assertEqual(sum(c.args[2]['method']=='resume' for c in self.api.http.post.call_args_list),1)

    def test_change(self):
        nonce=self.check()
        self.rows[0]['Campaigns'][0]['DailyBudget']['Amount']+=1
        with self.assertRaises(ValueError):
            self.commit(nonce)
        self.assertTrue(all(c.args[2]['method']=='get' for c in self.api.http.post.call_args_list))

    def test_no_data(self):
        self.stats.return_value={}
        self.guard()
        with self.assertRaises(ValueError):
            self.check()

    def test_review(self):
        m.submit(dict(self.values,operation='notify'))
        self.stats.return_value={7:(10,2,6100)}
        self.assertIn('вручную',self.guard())
        self.api.http.post.assert_not_called()
        with self.assertRaises(ValueError):
            self.check()

    def test_off(self):
        os.environ.pop('CLICKISE_ACTIVATION_LOGIN')
        with self.assertRaises(ValueError):
            self.check()

    def test_disabled_for_jury(self):
        self.assertFalse(ls.enabled('demo'))
        self.assertFalse(ls.enabled('other'))

    def test_report_failure(self):
        self.stats.side_effect=TimeoutError()
        with self.assertRaises(TimeoutError):
            self.guard()
        with self.assertRaises(ValueError):
            self.check()

    def test_cap(self):
        self.rows[0]['Campaigns'][0]['DailyBudget']['Amount']=6000000000
        with self.assertRaises(ValueError):
            self.check()

    def test_rearm_invalidates_confirmation(self):
        nonce=self.check()
        for op in ('disarm','arm'):
            m.submit(dict(self.values,operation=op))
        self.guard()
        with self.assertRaises(ValueError):
            self.commit(nonce)

    def first(self):
        self.stats.return_value={}
        self.s.put('current','submitted_7',self.item)
        row=self.rows[0]['Campaigns'][0]
        row.update(Currency='RUB',Statistics=dict(Impressions=0,Clicks=0))
        self.api.http.post.side_effect=[{'result':self.rows[0]}]
        return row

    def test_first_launch(self):
        self.first()
        self.assertIn('Первый',self.guard())
        self.assertIn('включение',self.commit(self.check()))

    def test_impression_after_check(self):
        row=self.first()
        self.guard()
        nonce=self.check()
        row['Statistics']['Impressions']=1
        with self.assertRaises(ValueError):
            self.commit(nonce)
        self.assertTrue(all(c.args[2]['method']=='get' for c in self.api.http.post.call_args_list))

    def test_ambiguous_first(self):
        for changes in [dict(Statistics=None),dict(Statistics=dict(Impressions=0,Clicks=1)),
                        dict(Currency='EUR'),dict(StartDate='2025-01-01'),dict(State='ON')]:
            self.first().update(changes)
            self.assertIn('неизвестен',self.guard())
        self.first()
        self.stats.return_value=None
        self.assertIn('неизвестен',self.guard())
