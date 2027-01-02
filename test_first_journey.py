"""One local campaign through the production handlers with an in-memory API."""
from datetime import datetime
import os
from unittest import TestCase
from unittest.mock import patch
from zoneinfo import ZoneInfo
import direct_review
import moderation
import launch_safety
import test_launch_flow

class Cabinet:
    def __init__(self):
        self.rows={key:[] for key in ('Campaigns','AdGroups','Ads','Keywords','AdExtensions','SitelinksSets')}
        self.writes=[]

    def post(self,url,headers,body):
        service=url.split('/')[-1]
        method=body['method']
        params=body['params']
        if method=='get':
            key=next(k for k in self.rows if k.lower()==service)
            return {'result':{key:self.rows[key]}}
        self.writes.append((service,method))
        if method=='add':
            key,items=next(iter(params.items()))
            ids=[]
            for item in items:
                idx=len(self.rows[key])+1
                row=dict(item,Id=idx)
                if key=='Campaigns':
                    row.update(State='OFF',Status='DRAFT',Currency='RUB',Statistics=dict(Impressions=0,Clicks=0))
                if key in ('Keywords','Ads'):
                    row['CampaignId']=self.rows['AdGroups'][row['AdGroupId']-1]['CampaignId']
                if key=='Ads':
                    row['Status']='DRAFT'
                self.rows[key].append(row)
                ids.append({'Id':idx})
            return {'result':{'AddResults':ids}}
        ids=params['SelectionCriteria']['Ids']
        if method=='moderate':
            for ad in self.rows['Ads']:
                ad['Status']='ACCEPTED'
            self.rows['Campaigns'][0]['Status']='ACCEPTED'
        else:
            self.rows['Campaigns'][0]['State']={'resume':'ON','suspend':'SUSPENDED'}[method]
        return {'result':{method.title()+'Results':[{'Id':i} for i in ids]}}

class Journey(TestCase):
    def test_search(self):
        self.journey(False)

    def test_network(self):
        self.journey(True)

    def journey(self,network):
        flow=test_launch_flow.Flow()
        flow.setUp()
        self.addCleanup(flow.doCleanups)
        db=flow.store
        api=Cabinet()
        self.enterContext(patch.dict(os.environ,CLICKISE_ACTIVATION_LOGIN='one',REPORT_CURRENCY='RUB',
            CLICKISE_EMPTY_DRAFT_LOGIN='one',CLICKISE_SEARCH_DRAFT_LOGIN='one',YANDEX_DIRECT_OAUTH_TOKEN='mock'))
        self.enterContext(patch('integrations.http.JsonHttpClient.post',side_effect=api.post))
        flow.data.update(niche='ремонт кофемашин',phrases='ремонт кофемашин\nремонт кофемашин цена',
                         geography='Казань',region='43',rsya_terms='кофемашины')
        version=flow.export()['Контроль передачи']['version']
        draft=flow.export(control_version=version,control='approve')
        direct_review.form(db,draft)
        ticket,name,*_=db.get('current','empty_ticket')
        if network:
            import network_transfer as n
            ad=draft['Варианты объявлений'][0]
            groups=n.prepare(draft,ad['Заголовок'],ad['Текст'],'test-image')
            n.reviewed_package(db,draft,groups,name,1)
            api.rows['Campaigns'].append(dict(Id=1,Name=name,StartDate=db.get('current','empty_ticket')[2],
                State='OFF',Status='DRAFT',Currency='RUB',Statistics=dict(Impressions=0,Clicks=0),
                UnifiedCampaign=dict(BiddingStrategy=dict(Search=dict(BiddingStrategyType='SERVING_OFF'),
                Network=dict(BiddingStrategyType='NETWORK_DEFAULT')))))
            n.transfer(moderation.YandexDirectClient('mock','one'),1,name,groups,db)
            moderation.register(db,version,1,name,groups,'Ads_',source=db,key='network-1')
        else:
            direct_review.submit(dict(account='one',project='audit',mode='search',ticket=ticket,confirm=name))
        row,=api.rows['Campaigns']
        item=db.get('current','direct_1')
        self.assertEqual(len(item['ids']),len(api.rows['Ads']))
        data=dict(account='one',project='audit',campaign_id='1',version=version,confirm=name)
        def submit(operation,**kwargs):
            return moderation.submit(dict(data,operation=operation,**kwargs))
        submit('stop')
        row['DailyBudget']={'Amount':500000000}
        submit('inspect')
        submit('moderate',inspection=db.get('current','inspection_1')[0])
        launch=datetime.fromisoformat(row['StartDate']).replace(tzinfo=ZoneInfo('Europe/Moscow'))
        self.enterContext(patch('launch_safety.datetime')).now.return_value=launch
        today=launch.date()
        submit('arm',cap='3000')
        client=moderation.YandexDirectClient('mock','one')
        with patch('performance.campaign_stats',return_value={}) as stats:
            def check():
                return moderation.guard(db,client,item,'mock',today)
            self.assertIn('Первый',check())
            submit('launch_check')
            submit('activate',launch=db.get('current','launch_check_1')[0])
            self.assertEqual(row['State'],'ON')
            stats.return_value={1:(500,80,3000)}
            check()
            self.assertEqual(row['State'],'SUSPENDED')
            self.assertIn('не разрешён',check())
        self.assertEqual(api.writes[-4:],[('campaigns','suspend'),('ads','moderate'),('campaigns','resume'),('campaigns','suspend')])
