from decimal import Decimal
from unittest import TestCase
from unittest.mock import patch
import owner_dashboard as d


@patch('performance.campaign_stats')
class Dashboard(TestCase):
    def page(self, post=False):
        return d.render('private','secret',[dict(Id=111111,Name='<private>',State='OFF')],30,post).decode()

    def test_missing(self, stats):
        stats.return_value = None
        self.assertIn('формируется', self.page())
        stats.return_value = {}
        self.assertIn('нет статистики', self.page())
        stats.side_effect = ValueError('secret')
        page = self.page()
        self.assertIn('Не удалось', page)
        self.assertNotIn('secret', page)
        self.assertIn('&lt;private&gt;', page)

    @patch('owner_dashboard.secret',return_value='configured')
    @patch('audit_model.complete',return_value='<unsafe>')
    def test_analysis(self, complete, config, stats):
        stats.return_value = {111111:(100,10,Decimal(50)),222222:(300,0,Decimal(0))}
        page = self.page()
        self.assertIn('2.50%',page)
        self.assertIn('5.00',page)
        complete.assert_not_called()
        self.assertIn('&lt;unsafe&gt;', self.page(True))
        for value in ('private','111111','222222','secret'):
            self.assertNotIn(value,str(complete.call_args))
