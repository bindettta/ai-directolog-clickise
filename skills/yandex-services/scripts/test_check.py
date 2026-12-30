import unittest
from unittest.mock import patch
import check

class Checks(unittest.TestCase):
    @patch('check.build_opener')
    @patch('check.secret',return_value='dummy')
    def test_local(self,key,opener):
        for name in 'direct business metrika disk wordstat webmaster'.split():
            check.check(name,{'prefix':'test'})
        check.check('wordstat',{'prefix':'test'},True)
        opener.assert_not_called()

    def test_path(self):
        with self.assertRaises(ValueError):
            check.secret('../file')

    @patch('check.build_opener')
    @patch('check.secret',return_value='dummy')
    def test_services(self,key,opener):
        cases={'direct':[{'result':{'Campaigns':[{}]}}],
               'business':[{'result':{'Businesses':[{}]}}],
               'metrika':[{'counters':[{'id':2}]},{'goals':[{'id':3}]}],
               'webmaster':[{'user_id':1},{'hosts':[{}]}],
               'disk':[{'total_space':1}], 'wordstat':[{'results':[{}]}]}
        for name,answers in cases.items():
            with patch('check.json.load',side_effect=answers):
                self.assertTrue(check.check(name,dict(prefix='test',counter='2',goal='3'),True,'test'))
