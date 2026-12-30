from unittest import TestCase
from campaign_join import combine

class Join(TestCase):
    def test_exact(self):
        data = dict(data=[dict(dimensions=[dict(id=str(k))],metrics=[20,h]) for k,h in [(3,9),(1,2),(4,0)]])
        result = combine({1:(50,10,101),2:(30,5,50),4:(5,2,20)}, data)
        self.assertEqual(result['matched'],2)
        a,b,c = result['rows']
        self.assertEqual(a[5],50.5)
        self.assertIsNone(b[4])
        self.assertIn("Проверьте",c[-1])
        self.assertFalse(combine({4:(5,2,20)},dict(data,sampled=True))['rows'][0][-1])

    def test_partial(self):
        with self.assertRaises(ValueError):
            combine({},dict(data=[],total_rows=1))
