from unittest import TestCase
from unittest.mock import patch
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import owner_crm as crm

class CRM(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.amo=dict(host='demo.amocrm.ru',token='fake-key')
        self.bitrix=dict(webhook='https://demo.bitrix24.ru/rest/1/fake-key/')

    @patch('owner_crm.build_opener')
    def test_examples_offline(self,opener):
        for p in crm.NAMES:
            self.assertIn('выборке — 10',crm.page(self.root,'demo-'+p).decode())
        opener.assert_not_called()

    def test_domains(self):
        for cfg in [dict(self.amo,host='demo.amocrm.ru.other.ru'),dict(self.amo,token='bad\nkey')]:
            with self.assertRaises(ValueError):
                crm.request('amo',cfg)
        with self.assertRaises(ValueError):
            crm.request('bitrix',dict(webhook=self.bitrix['webhook']+'../'))

    @patch('owner_crm.build_opener')
    def test_read(self,opener):
        for p,cfg,payload in [('amo',self.amo,{'_embedded':{'leads':[dict(pipeline_id=5,status_id=142,name='PRIVATE')]}}),
                              ('bitrix',self.bitrix,{'result':{'items':[dict(categoryId=0,stageId='WON')]}})]:
            file=self.root/f'clickise-crm-{p}.json'
            file.write_text(json.dumps(cfg))
            file.chmod(0o644)
            with self.assertRaises(ValueError):
                crm.config(self.root,p)
            file.chmod(0o600)
            r=opener.return_value.open.return_value.__enter__.return_value
            r.status=200
            r.read.return_value=json.dumps(payload).encode()
            html=crm.page(self.root,'read-'+p).decode()
            self.assertIn('выборке — 1',html)
            self.assertNotIn('PRIVATE',html)
            self.assertNotIn('fake-key',html)
            req=opener.return_value.open.call_args.args[0]
            self.assertEqual(req.get_method(),'GET' if p=='amo' else 'POST')
            if p=='bitrix':
                self.assertTrue(req.full_url.endswith('/crm.item.list.json'))
