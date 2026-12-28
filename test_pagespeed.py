import unittest
from unittest.mock import Mock
from pagespeed import check


class PageSpeedTests(unittest.TestCase):
    def setUp(self):
        self.url = "https://example.org"
        self.data = {"finalUrl": self.url, "categories": {"performance": {"score": 0.3}},
                     "audits": {k: {"numericValue": 0} for k in (
                         "largest-contentful-paint", "cumulative-layout-shift", "total-blocking-time")}}

    def test_both(self):
        request = Mock(return_value=self.data)
        report = check(self.url, "abc", request)
        self.assertIn("Оба", report["Статус"])
        self.assertEqual(report["mobile"]["Performance"], 30)
        self.assertEqual([c.args[1] for c in request.call_args_list], ["mobile", "desktop"])

    def test_partial(self):
        for error in [TimeoutError(), {}, dict(self.data, runtimeError={"code": "error"})]:
            result = check(self.url, "v", Mock(side_effect=[error, self.data]))
            self.assertIn("не завершена", result["Статус"])

    def test_private_parameters(self):
        request = Mock()
        check(self.url + "?token=x", "v", request)
        request.assert_not_called()
