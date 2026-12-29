"""Local draft storage and explicit read-only account selection."""
import json
import os
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from integrations.config import secret
from integrations.yandex_direct.client import YandexDirectClient


def profiles():
    configured = os.getenv("CLICKISE_LOGINS") or os.getenv("YANDEX_DIRECT_CLIENT_LOGIN", "")
    return list(dict.fromkeys(["demo"] + [s.strip() for s in configured.split(",")
                                         if re.fullmatch(r"[a-zA-Z0-9._-]{1,80}", s.strip())]))


def verify(login):
    if login == "demo" or login not in profiles():
        raise ValueError
    api = YandexDirectClient(secret("YANDEX_DIRECT_OAUTH_TOKEN"), login)
    result = api.get_campaigns(["Id"])
    if not isinstance(result.get("result", {}).get("Campaigns"), list):
        raise ValueError


class Project:
    def __init__(self, account, name):
        if account not in profiles() or not re.fullmatch(r"[\w .-]{1,60}", name):
            raise ValueError
        self.key = (account, name)
        folder = Path(os.getenv("CLICKISE_DATA") or Path(__file__).parent / ".local-projects")
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path = folder / "drafts.sqlite"
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS artifacts(
                account TEXT, project TEXT, version TEXT, kind TEXT, payload TEXT,
                PRIMARY KEY(account, project, version, kind))""")

    def get(self, version, kind):
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT payload FROM artifacts WHERE account=? AND project=? AND version=? AND kind=?",
                             (*self.key, version, kind)).fetchone()
        return json.loads(row[0]) if row else None

    def put(self, version, kind, value):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT OR REPLACE INTO artifacts VALUES(?,?,?,?,?)",
                       (*self.key, version, kind, json.dumps(value, ensure_ascii=False)))

    def claim(self, kind, expected):
        """Atomically consume the current approval once."""
        with closing(sqlite3.connect(self.path)) as db, db:
            changed = db.execute("""UPDATE artifacts SET payload='null'
                WHERE account=? AND project=? AND version='current' AND kind=? AND payload=?""",
                (*self.key, kind, json.dumps(expected, ensure_ascii=False)))
            if changed.rowcount != 1:
                raise ValueError("Подтверждение устарело")

    def reserve(self, version):
        """Keep the reservation on uncertain writes, including timeouts."""
        with closing(sqlite3.connect(self.path)) as db, db:
            changed = db.execute("INSERT OR IGNORE INTO artifacts VALUES(?,?,?,?,?)",
                                 (*self.key, version, "reserved", "true"))
            if changed.rowcount != 1:
                raise ValueError("Повтор заблокирован. Сверьте результат в кабинете.")
