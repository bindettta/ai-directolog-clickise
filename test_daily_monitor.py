import os
from datetime import date
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import daily_monitor as m

DAY = date(2026,12,29)
NOW = {101:(1200,24,Decimal('1500')),102:(300,0,Decimal('0'))}
OLD = {101:(1500,35,Decimal('1200'))}
ENV = dict(REPORT_LOGIN='sample',CLICKISE_LOGINS='sample',REPORT_LABEL='Демо',
           REPORT_CURRENCY='RUB',YANDEX_DIRECT_OAUTH_TOKEN='dummy',REPORT_BOT_TOKEN='123:demo')


@patch.dict(os.environ, ENV, clear=True)
class Monitor(TestCase):
    def test_summary(self):
        text = m.report('Демо',DAY,NOW,OLD,1500)
        for word in ('62.50','1.60%', 'порог', 'кликов меньше','без кликов'):
            self.assertIn(word,text)

    def test_missing(self):
        with self.assertRaises(RuntimeError):
            m.report('Демо',DAY,None,OLD)
        self.assertIn('неизвестен',m.report('Демо',DAY,{},OLD))

    @patch('daily_monitor.telegram')
    @patch('performance.campaign_stats',side_effect=[NOW,OLD])
    def test_preview(self,stats,send):
        self.assertIn('Демо',m.run())
        first,last = [date.fromisoformat(call.args[1]) for call in stats.call_args_list]
        self.assertEqual((first-last).days,7)
        with self.assertRaises(ValueError):
            m.run(True)
        send.assert_not_called()
        self.assertEqual(stats.call_count,2)

    @patch('daily_monitor.telegram',side_effect=[12,TimeoutError()])
    def test_once(self,send):
        with TemporaryDirectory() as folder:
            path = Path(folder)/'db'
            for _ in range(2):
                self.assertEqual(m.deliver(path,'one',DAY,'-10','body'),'sent 12')
            with self.assertRaises(TimeoutError):
                m.deliver(path,'two',DAY,'-11','body')
            self.assertEqual(m.deliver(path,'two',DAY,'-11','body'),'uncertain')
            self.assertEqual(send.call_count,2)

    @patch('performance.campaign_stats')
    def test_wrong_profile(self,stats):
        os.environ['CLICKISE_LOGINS']='other'
        with self.assertRaises(ValueError):
            m.run()
        stats.assert_not_called()

    @patch('daily_monitor.build_opener')
    def test_destination(self,opener):
        response = opener.return_value.open.return_value.__enter__.return_value
        response.read.return_value = b'{"ok":true,"result":{"chat":{"id":-11},"message_id":12}}'
        with self.assertRaises(RuntimeError):
            m.telegram('123:demo','-10','body')
        self.assertEqual(m.telegram('123:demo','-11','body'),12)
