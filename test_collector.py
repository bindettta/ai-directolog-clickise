import unittest

from integrations.collector import ReadOnlyCollector


class FakeDirect:
    client_login = "demo-login"

    def __init__(self):
        self.calls = []

    def get_campaigns(self, fields=None):
        self.calls.append(fields)
        return {"result": {"Campaigns": [{"Id": 1, "Name": "Demo"}]}}


class FakeWordstat:
    def __init__(self):
        self.calls = []

    def top_requests(self, phrase, num_phrases):
        self.calls.append((phrase, num_phrases))
        return {"totalCount": 1, "results": [{"phrase": phrase}]}


class CollectorTests(unittest.TestCase):
    def test_collects_direct_and_wordstat_in_one_read_only_result(self):
        direct, wordstat = FakeDirect(), FakeWordstat()
        result = ReadOnlyCollector(direct, wordstat).collect("стоматолог", ["Id"])
        self.assertEqual(result["mode"], "read_only")
        self.assertEqual(result["direct"]["client_login"], "demo-login")
        self.assertEqual(result["direct"]["campaigns"]["result"]["Campaigns"][0]["Id"], 1)
        self.assertEqual(result["wordstat"]["data"]["totalCount"], 1)
        self.assertEqual(direct.calls, [["Id"]])
        self.assertEqual(wordstat.calls, [("стоматолог", 10)])

    def test_collect_without_phrase_does_not_call_wordstat(self):
        direct, wordstat = FakeDirect(), FakeWordstat()
        result = ReadOnlyCollector(direct, wordstat).collect()
        self.assertIsNone(result["wordstat"])
        self.assertEqual(wordstat.calls, [])


if __name__ == "__main__":
    unittest.main()
