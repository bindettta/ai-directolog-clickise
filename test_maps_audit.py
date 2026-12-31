import importlib.util
import io
import json
import unittest
from pathlib import Path
from unittest.mock import patch

root = Path(__file__).parent/'skills/yandex-business-maps'
spec = importlib.util.spec_from_file_location('maps_audit',root/'scripts/maps_audit.py')
maps = importlib.util.module_from_spec(spec)
spec.loader.exec_module(maps)


class MapsAudit(unittest.TestCase):
    def test_manual(self):
        with patch.object(maps,'secret',side_effect=AssertionError):
            fields = maps.audit(json.loads((root/'assets/demo.json').read_text()))['Поля']
        self.assertIn('заполнить',fields['Способы оплаты'])
        self.assertIn('вручную',fields['Отзывы и ответы'])
        self.assertIn('Неприменимо',fields['Действующие акции'])

    def test_api(self):
        cfg = dict(prefix='demo',login='example',business_id=42)
        row = dict(Id=42,HasOffice='NO',Urls={'Items':[]},IsPublished='NO',Name='Demo')
        with patch.object(maps,'secret',return_value='dummy'),patch.object(maps,'build_opener') as opener:
            opener.return_value.open.return_value=io.BytesIO(json.dumps({'result':{'Businesses':[row]}}).encode())
            result=maps.audit(cfg,maps.read(cfg))
            req=opener.return_value.open.call_args.args[0]
            self.assertEqual(json.loads(req.data)['params']['SelectionCriteria'],{'Ids':[42]})
            self.assertEqual(json.loads(req.data)['method'],'get')
            self.assertIn('модерацию',result['Публикация'])
            self.assertIn('без офиса',result['Поля']['Адрес'])
            self.assertIn('заполнить',result['Поля']['Сайт и соцсети'])
            self.assertNotIn('dummy',str(result))

    def test_wrong_branch(self):
        for rows in ([],[{'Id':3}],[{'Id':2},{'Id':3}]):
            with patch.object(maps,'secret',return_value='dummy'),patch.object(maps,'build_opener') as opener:
                opener.return_value.open.return_value=io.BytesIO(json.dumps({'result':{'Businesses':rows}}).encode())
                with self.assertRaises(ValueError):
                    maps.read(dict(prefix='test',business_id=2))

    def test_no_id(self):
        with self.assertRaises(ValueError):
            maps.read(dict(business_id=None))

    def test_reason_required(self):
        with self.assertRaises(ValueError):
            maps.audit(dict(not_applicable={'Фото':''}))
