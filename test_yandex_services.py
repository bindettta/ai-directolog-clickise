import runpy
import sys
import unittest
from unittest.mock import patch
from integrations.yandex_services import SCRIPT


class YandexServicesTest(unittest.TestCase):
    def test_local_checks_never_call_api(self):
        config = SCRIPT.parents[1] / "assets/client.json"
        args = ["check", str(config), "direct", "metrika"]
        with patch.object(sys, "argv", args), patch("urllib.request.build_opener") as network:
            with patch("pathlib.Path.home", return_value=config.parent), self.assertRaises(SystemExit) as result:
                runpy.run_module("integrations.yandex_services", run_name="__main__")
            self.assertEqual(result.exception.code, 1)
            network.assert_not_called()
