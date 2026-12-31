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

    def test_comparison(self):
        raw = """А | сайт | a.ru | Ремонт от 1 500 ₽, гарантия
А | keys.so | a.ru | Ремонт от 990 руб, гарантия
А | 2ГИС | 123 | Выбрал потому что рядом
А | 2ГИС | 123 | Выбрал потому что рядом
Б | отзыв | 321 | Отлично <script>"""
        lines=m.local(dict(evidence=raw,landing='Позвоните'))
        for term in ('наблюдений 3','990 ₽','1500 ₽','потому что рядом','своём первом экране','Явную причину'):
            self.assertIn(term,str(lines))
        output=m.render({},lines).split(b'</main>',1)[0]
        self.assertIn(b'&lt;script&gt;',output)
        self.assertNotIn(b'<script>',output)
        self.assertIn('Строка 1',m.local(dict(evidence='ошибка'))[0])

    @patch('preflight.download',return_value='<h1>Товар | 500 ₽</h1>')
    def test_attach_html(self,download):
        data=dict(url='https://example.ru/',rival='Юг',evidence='Север | отзыв | 1 | Спасибо')
        m.inspect(data)
        self.assertIn('Юг | сайт | https://example.ru/ | Товар 500 ₽',data['evidence'])
        self.assertIn('Север',data['evidence'])

    @patch('market_review.pagespeed.check',return_value={'mobile':{'Performance':71},'desktop':'нет данных'})
    @patch('market_review.fetch',return_value=[dict(header='Ремонт',txt='за 500 ₽')])
    def test_sources(self,fetch,speed):
        for kind,term in [('speed','Performance'),('ads','Ремонт'),('local','Сравнить без API')]:
            raw=urlencode(dict(action=kind,site='a.ru',region='msk',url='https://a.ru/',consent='yes',rival='Точка')).encode()
            handler=Mock(command='POST',headers={'Content-Length':len(raw)},rfile=BytesIO(raw))
            m.handle(handler)
            self.assertIn(term,handler.reply.call_args.args[0].decode())
        speed.assert_called_once_with('https://a.ru/','market')
        fetch.assert_called_once_with('ads','a.ru','msk')

    def test_branch_evidence(self):
        raw = """А Юг | сайт | 1 | Доставка
А Юг | реклама | 2 | Доставка
А Юг | отзыв | 3 | Не выбрал из-за цены
А Центр | сайт | 4 | Гарантия
А Центр | отзыв | 5 | Отличная доставка"""
        lines=m.local(dict(evidence=raw))
        self.assertIn('доставка · 1 из 2 точек в выборке · А Юг',lines)
        self.assertNotIn('Возможная причина выбора',str(lines))
        self.assertNotIn('Сверьте тариф',str(lines))

    @patch('market_review.secret',return_value='key')
    @patch('market_review.fetch')
    @patch('preflight.inspect_site')
    def test_batch(self,inspect,fetch,secret):
        def answer(kind,name,region):
            if kind=='rivals':
                return [dict(name=n,cnt=c) for n,c in [('www.my.ru',99),('a.ru',8),('www.a.ru',9),('b.ru',6),('c.ru',4),('d.ru',1)]]
            if name=='c.ru':
                raise OSError
            return [dict(header='Цена 900 ₽',txt='ремонт')]
        fetch.side_effect=answer
        inspect.side_effect=lambda data,*a,**kw: {'Ошибка':'нет'} if 'b.ru' in data['website'] else {'text':'Ремонт 1200 ₽','Замечания':[]}
        data=dict(site='my.ru',region='msk',consent='yes',rival='Чужой',evidence='Х | отзыв | 1 | Хорошо')
        m.research(data,True)
        fetch.assert_not_called()
        inspect.assert_not_called()
        data['batch_consent']='yes'
        secret.return_value=''
        m.research(data,True)
        fetch.assert_not_called()
        secret.return_value='key'
        lines=str(m.research(data,True))
        self.assertEqual(fetch.call_count,4)
        self.assertEqual(inspect.call_count,4)
        for part in ('Сверьте тариф','b.ru · HTML недоступен','c.ru · нет доступных','общих ключей 9'):
            self.assertIn(part,lines)
        self.assertNotIn('d.ru',lines)
        self.assertNotIn('Чужой',data['evidence'])
        self.assertIn('Х | отзыв',data['evidence'])

    @patch('market_review.fetch')
    @patch('preflight.download',return_value='<h1>Ремонт</h1><button>Заказать</button>')
    def test_sites_without_key(self,download,fetch):
        data=dict(site='my.ru',manual='www.my.ru\na.ru\nb.ru',action='sites')
        raw=urlencode(data).encode()
        handler=Mock(command='POST',headers={'Content-Length':len(raw)},rfile=BytesIO(raw))
        m.handle(handler)
        body=handler.reply.call_args.args[0].decode()
        self.assertIn('Кандидатов 2',body)
        self.assertIn('a.ru | сайт',body)
        self.assertEqual(download.call_count,3)
        fetch.assert_not_called()
        self.assertTrue(m.local(dict(data,evidence='a.ru | сайт | 1 | Ремонт')))
