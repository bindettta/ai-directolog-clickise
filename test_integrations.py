import json
import unittest

from integrations.http import JsonHttpClient
from integrations.wordstat import WordstatClient
from integrations.yandex_direct import YandexDirectClient


class FakeResponse:
    def __init__(self, payload):
        self.payload = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return self.payload


class Recorder:
    def __init__(self, payload):
        self.payload = payload
        self.request = None

    def __call__(self, request, timeout):
        self.request = request
        self.timeout = timeout
        return FakeResponse(self.payload)


class IntegrationTests(unittest.TestCase):
    def test_direct_campaigns_is_read_only_and_uses_client_login(self):
        recorder = Recorder({"result": {"Campaigns": []}})
        client = YandexDirectClient(
            "oauth-test", "test-login", JsonHttpClient(opener=recorder),
            base_url="https://direct.test/json/v5",
        )
        result = client.get_campaigns()
        self.assertEqual(result["result"]["Campaigns"], [])
        self.assertEqual(recorder.request.full_url, "https://direct.test/json/v5/campaigns")
        self.assertEqual(recorder.request.get_header("Client-login"), "test-login")
        self.assertEqual(json.loads(recorder.request.data)["method"], "get")

    def test_wordstat_top_requests_uses_cloud_api_key_and_folder(self):
        recorder = Recorder({"totalCount": 3, "results": []})
        client = WordstatClient(
            "key-test", "folder-test", JsonHttpClient(opener=recorder),
            endpoint="https://wordstat.test/topRequests",
        )
        result = client.top_requests("стоматолог", 5)
        self.assertEqual(result["totalCount"], 3)
        self.assertEqual(recorder.request.full_url, "https://wordstat.test/topRequests")
        self.assertEqual(recorder.request.get_header("Authorization"), "Api-Key key-test")
        self.assertEqual(json.loads(recorder.request.data)["folderId"], "folder-test")

    def test_clients_require_secrets(self):
        with self.assertRaises(ValueError):
            YandexDirectClient("", "login")
        with self.assertRaises(ValueError):
            WordstatClient("key", "")


if __name__ == "__main__":
    unittest.main()
