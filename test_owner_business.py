import unittest
from unittest.mock import patch, Mock
from io import BytesIO
import owner_business as b
import jury


class Business(unittest.TestCase):
    def test_owner(self):
        h=Mock(path='/owner/business')
        h.path='/owner/business'
        self.assertTrue(jury.JuryHandler.is_owner_page(h))
        h.path='/owner/business?login=other'
        self.assertFalse(jury.JuryHandler.is_owner_page(h))

    def test_no_access(self):
        h=Mock(command='POST',rfile=BytesIO(b'action=audit'),headers={'Content-Length':'12'})
        with patch.object(b,'config',side_effect=AssertionError):
            b.handle(h,None)
        self.assertIn('Ручная проверка',h.reply.call_args.args[0].decode())

    def test_manual(self):
        page=b.result(dict(f0='<shop>',f1='-',extra='Парковка = н/п только доставка',
                           m00='0',m01='8',e0='Ремонт',e1='Скидка',
                           peers='А|1250|4,5\nБ|1000|4,7'))
        for t in ('&lt;shop&gt;','Уточнить и заполнить','только доставка','0 → 8','-250 ₽','+0.20','История'):
            self.assertIn(t,page)
        self.assertNotIn('<h3>Акция',page)
        with self.assertRaises(ValueError):
            b.result(dict(peers='А|0|4\nБ|100|5'))

    def test_list(self):
        with patch.object(b.maps,'request_profiles',side_effect=[
                {'Businesses':[dict(Id=1,Name='<A>')],'LimitedBy':1},
                {'Businesses':[dict(Id=2)]}]) as get:
            page=b.directory({})
            self.assertIn('&lt;A&gt;',page)
            self.assertEqual(get.call_args.args[1]['Page']['Offset'],1)
            self.assertEqual(page.count('Проверить филиал'),2)

    def test_no_foreign_id(self):
        with patch.object(b.maps,'branches',return_value={1:{}}),patch.object(b.maps,'read') as read:
            with self.assertRaises(ValueError):
                b.profile({},2)
            read.assert_not_called()
