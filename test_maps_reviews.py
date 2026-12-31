import json
from unittest import TestCase
from unittest.mock import Mock
from io import BytesIO
import maps_reviews
import market_review


def sample():
    rows=[dict(id=1,text='Выбрал потому что рядом',stars=5,date='2026-12-01'),
          dict(id=1,text='Повтор',stars=2),dict(id=2,text='Не выбрал из-за цены',stars=1)]
    org=dict(schema='reviews/3',name='Сервис',branch='123',reviews=rows)
    return dict(schema='reviews-batch/1',organizations=[org,dict(org,branch='456',status='partial',excluded_unknown_dates=2)])


class Maps(TestCase):
    def test_batch(self):
        blob=json.dumps(sample()).encode()
        h=Mock(command='POST',headers={'X-Maps-Import':'1','Content-Length':len(blob)},rfile=BytesIO(blob))
        market_review.handle(h)
        data=json.loads(h.reply.call_args.args[0])
        self.assertEqual(len(data['evidence']),2)
        for word in ('№123','№456','неполная','при сборе 2','3.00 из 5','повторных ID 1','локация 1/2'):
            self.assertIn(word,str(data['lines']))
        lines=market_review.local(dict(evidence='\n'.join(data['evidence'])))
        self.assertEqual(sum('Возможная причина' in t for t in lines),2)

    def test_single_and_limits(self):
        org=sample()['organizations'][0]
        self.assertEqual(len(maps_reviews.report(json.dumps(org).encode())['evidence']),1)
        for bad in [{},dict(org,branch=''),dict(sample(),organizations=[org,org])]:
            with self.assertRaises((ValueError,KeyError)):
                maps_reviews.report(json.dumps(bad).encode())

    def test_summary_survives_comparison_as_text(self):
        html=market_review.render({'maps_summary':'Юг </textarea><script>bad()</script>'},['Отчёт']).decode()
        self.assertIn('Юг &lt;/textarea&gt;',html)
        self.assertNotIn('<script>bad()',html)
        self.assertIn('<details open>',html)
