from unittest import TestCase
from unittest.mock import Mock
from integrations.yandex_direct.draft_campaign import create_empty


class EmptyTest(TestCase):
    def test_create_once(self):
        args = ("demo", "ТЕСТ CLICKISE — demo", "2099-01-01")
        row = dict(Id=4, Name=args[1])
        found = {"result":{"Campaigns":[row]}}
        http = Mock()
        http.post.side_effect = [{"result":{"Campaigns":[]}}, {"result":{"AddResults":[{"Id":4}]}}, found, found]
        with self.assertRaises(ValueError):
            create_empty("dummy", *args, confirmation=None, http=http)
        for key in ["verified", "existing"]:
            self.assertEqual(create_empty("dummy", *args, confirmation=args, http=http)[key], [row])
        self.assertEqual([c.args[2]["method"] for c in http.post.call_args_list], ["get","add","get","get"])
