"""One shared test account, ephemeral drafts, loopback only."""
import base64
import os
import secrets
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from app import Handler, HTTPServer


class Quota:
    """Shared lifetime call caps. Reserve before sending, including failed attempts."""
    def __init__(self, path, limits):
        self.path = path
        self.limits = {k: v for k, v in limits.items() if v > 0}
        if self.limits:
            if not path or not Path(path).is_absolute():
                raise ValueError("Укажите абсолютный путь JURY_QUOTA_DB вне каталога проекта")
            with closing(sqlite3.connect(path)) as db:
                db.execute("CREATE TABLE IF NOT EXISTS calls(route TEXT PRIMARY KEY, used INTEGER NOT NULL)")

    def reserve(self, route):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT OR IGNORE INTO calls VALUES (?,0)", (route,))
            return db.execute("UPDATE calls SET used=used+1 WHERE route=? AND used<?",
                              (route, self.limits[route])).rowcount == 1


class JuryHandler(Handler):
    jury = True

    @property
    def services(self):
        return self.server.quota.limits

    def authorized(self):
        actual = self.headers.get("Authorization", "").encode()
        if secrets.compare_digest(actual, self.server.authorization):
            return True
        self.send_response(401)
        self.send_header("WWW-Authenticate", 'Basic realm="AI Directolog"')
        self.end_headers()
        return False

    def do_GET(self):
        if self.authorized():
            super().do_GET()

    def do_POST(self):
        if not self.authorized():
            return
        if self.path not in ("/", "/export", "/check", "/audit") and self.path not in self.services:
            return self.send_error(403)
        super().do_POST()


def serve():
    password = os.environ.pop("JURY_PASSWORD", "")
    if len(password) < 16 or not password.isascii() or not password.isprintable():
        raise SystemExit("Задайте JURY_PASSWORD (минимум 16 печатных ASCII-символов)")
    os.environ.pop("CLICKISE_LOGINS", None)
    os.environ.pop("YANDEX_DIRECT_CLIENT_LOGIN", None)
    with TemporaryDirectory() as folder, HTTPServer(("127.0.0.1", 8010), JuryHandler) as server:
        os.environ["CLICKISE_DATA"] = folder
        server.quota = Quota(os.getenv("JURY_QUOTA_DB"), {
            "/demand": int(os.getenv("JURY_WORDSTAT_LIMIT", "0")),
            "/suggest": int(os.getenv("JURY_MODEL_LIMIT", "0"))})
        server.public_host = os.getenv("JURY_HOST", "")
        if server.public_host and not re.fullmatch(r"[a-z0-9-]+(?:[.][a-z0-9-]+)+", server.public_host):
            raise SystemExit("JURY_HOST должен содержать только имя хоста")
        server.authorization = b"Basic " + base64.b64encode(("jury:" + password).encode())
        server.serve_forever()


if __name__ == "__main__":
    serve()
