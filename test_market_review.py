from unittest import TestCase
from unittest.mock import patch,Mock
from io import BytesIO
from urllib.parse import urlencode
import market_review as m
import jury


class Market(TestCase):
    def test_domain(self):
        for bad in ['https://example.ru','example.ru/path','example.ru?x=y','user@example.ru','127.0.0.1']:
            with self.assertRaises(ValueError):
                m.domain(bad)
        self.assertTrue(m.domain('пример.рф').startswith('xn--'))

    def test_local(self):
        results=m.local(dict(site='my.ru',manual='my.ru 80\nb.ru 12\na.ru 19\nb.ru 8',
                             texts='Доставка 1 день\nДоставка 1 день\nГарантия',
                             ad='Гарантия на окна',landing='Заказать окно',metrics='1000 50 500 5',
                             judged='10',correct='8',danger='1'))
        self.assertEqual(len([s for s in results if 'общих ключей' in s]),2)
        self.assertTrue(results[0].startswith('a.ru'))
        for term in ('100.00 ₽','80.0%','A/B','гарантия','текстов в выборке — 2'):
            self.assertIn(term,str(results))

    @patch('market_review.secret',return_value='hidden-token')
    @patch('market_review.build_opener')
    def test_api(self,opener,secret):
        for kind,route in m.ROUTES.items():
            opener.return_value.open.return_value.__enter__.return_value.read.return_value=b'{"data":[]}'
            self.assertEqual(m.fetch(kind,'example.ru','msk'),[])
            request=opener.return_value.open.call_args.args[0]
            self.assertIn('/context/'+route[0]+'?',request.full_url)
            self.assertNotIn('hidden-token',request.full_url)
            self.assertEqual(request.get_header('X-keyso-token'),'hidden-token')
            self.assertIsNone(request.data)

    @patch('market_review.fetch',return_value=[dict(name='other.ru',cnt=21)])
    @patch('market_review.secret',return_value='hidden-token')
    def test_consent(self,secret,fetch):
        for consent in ('no','yes'):
            raw=urlencode(dict(site='demo.ru',region='msk',action='rivals',consent=consent,ad='<secret>')).encode()
            handler=Mock(path='/owner/market',command='POST',headers={'Content-Length':len(raw)},rfile=BytesIO(raw))
            self.assertTrue(jury.JuryHandler.is_owner_page(handler))
            m.handle(handler)
            html=handler.reply.call_args.args[0].decode()
            self.assertNotIn('<secret>',html)
            self.assertNotIn('hidden-token',html)
            if consent=='no':
                fetch.assert_not_called()
            else:
                fetch.assert_called_once_with('rivals','demo.ru','msk')
                self.assertIn('other.ru',html)

    def test_invalid(self):
        for row in [dict(metrics='1 2 3 4'),dict(judged='3',correct='3',danger='1')]:
            with self.assertRaises(ValueError):
                m.local(row)
