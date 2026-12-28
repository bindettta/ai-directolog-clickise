"""Minimal read-only Wordstat client for the existing Yandex Cloud route."""
from typing import Optional

from integrations.http import ApiError, JsonHttpClient


class WordstatClient:
    def __init__(
        self,
        api_key: str,
        folder_id: str,
        http: Optional[JsonHttpClient] = None,
        endpoint: str = "https://searchapi.api.cloud.yandex.net/v2/wordstat/topRequests",
    ):
        if not api_key or not folder_id:
            raise ValueError("api_key and folder_id are required")
        self.api_key = api_key
        self.folder_id = folder_id
        self.http = http or JsonHttpClient()
        self.endpoint = endpoint

    def top_requests(self, phrase: str, num_phrases: int = 10, *, region=None) -> dict:
        """Return related popular queries for a phrase."""
        if not phrase.strip():
            raise ValueError("phrase must not be empty")
        if not 1 <= num_phrases <= 100:
            raise ValueError("num_phrases must be between 1 and 100")
        payload = {
            "phrase": phrase,
            "folderId": self.folder_id,
            "numPhrases": str(num_phrases),
        }
        if region is not None:
            if not region.isascii() or not region.isdigit() or not 1 <= len(region) <= 10 or int(region) == 0:
                raise ValueError("Invalid region")
            payload["regions"] = [region]
        result = self.http.post(
            self.endpoint,
            {"Authorization": f"Api-Key {self.api_key}"},
            payload,
        )
        if "error" in result:
            raise ApiError(f"Wordstat error: {result['error']}")
        return result
