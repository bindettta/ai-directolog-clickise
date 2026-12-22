"""Read-only data collection for the AI-directolog.

This module is the boundary between API clients and the skill. It returns a
plain dictionary that can be passed to an analysis step. No mutation methods
are exposed here.
"""
from datetime import datetime, timezone
from typing import Optional, Sequence

from integrations.config import optional, secret
from integrations.wordstat import WordstatClient
from integrations.yandex_direct import YandexDirectClient


class ReadOnlyCollector:
    def __init__(self, direct: YandexDirectClient, wordstat: WordstatClient):
        self.direct = direct
        self.wordstat = wordstat

    @classmethod
    def from_environment(cls) -> "ReadOnlyCollector":
        return cls(
            YandexDirectClient(
                oauth_token=secret("YANDEX_DIRECT_OAUTH_TOKEN"),
                client_login=secret("YANDEX_DIRECT_CLIENT_LOGIN"),
            ),
            WordstatClient(
                api_key=secret("YANDEX_WORDSTAT_API_KEY"),
                folder_id=secret("YANDEX_WORDSTAT_FOLDER_ID"),
            ),
        )

    def collect(
        self,
        phrase: Optional[str] = None,
        campaign_fields: Optional[Sequence[str]] = None,
    ) -> dict:
        """Collect campaigns and, when requested, Wordstat suggestions."""
        result = {
            "mode": "read_only",
            "collected_at": datetime.now(timezone.utc).isoformat(),
            "direct": {
                "client_login": self.direct.client_login,
                "campaigns": self.direct.get_campaigns(campaign_fields),
            },
            "wordstat": None,
        }
        if phrase is not None:
            result["wordstat"] = {
                "phrase": phrase,
                "data": self.wordstat.top_requests(
                    phrase,
                    int(optional("YANDEX_WORDSTAT_NUM_PHRASES", "10")),
                ),
            }
        return result
