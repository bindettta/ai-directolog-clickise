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

    def owner(self):
        if not self.valid_origin(post=self.command == "POST"):
            return self.send_error(403)
        folder = Path.home() / ".secrets"
        key = folder / "aidirectolog-owner"
        if not key.is_file() or key.stat().st_mode & 0o077:
            return self.send_error(404)
        password = key.read_bytes().strip()
        expected = b"Basic " + base64.b64encode(b"owner:" + password)
        if len(password) < 24 or not secrets.compare_digest(
                self.headers.get("Authorization", "").encode(), expected):
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="Owner"')
            self.end_headers()
            return
        if self.path == "/owner/creatives":
            import owner_creatives
            return owner_creatives.handle(self)
        if re.fullmatch(r"/owner/client(?:[?]id=[1-9][0-9]{0,15})?",self.path):
            import owner_client
            return owner_client.handle(self)
        if self.path in ("/owner/autotarget", "/owner/autotarget/log"):
            import ab_round
            return ab_round.handle(self)
        if self.path == "/owner/sales":
            import owner_sales
            return owner_sales.handle(self)
        if self.path == "/owner/crm":
            import owner_crm
            return owner_crm.handle(self, folder)
        if self.path == "/owner/morning":
            if self.command != "GET":
                return self.send_error(405)
            import owner_morning
            return self.reply(owner_morning.preview())
        if self.path == "/owner/center":
            if self.command != "GET":
                return self.send_error(405)
            import owner_center
            return self.reply(owner_center.page())
        if self.path == "/owner/business":
            import owner_business
            return owner_business.handle(self, folder)
        if self.path == "/owner/market":
            import market_review
            return market_review.handle(self)
        if self.path == "/owner/week":
            import weekly_plan
            return weekly_plan.handle(self)
        if self.path == "/owner/telegram":
            import telegram_wizard
            return telegram_wizard.handle(self)
        if self.path == "/owner/history":
            import owner_history
            return owner_history.handle(self)
        if self.path == "/owner/insights":
            if self.command == "POST":
                import owner_insights
                return owner_insights.handle(self, folder)
            import insights
            return self.reply(insights.page(owner=True))
        from integrations.yandex_direct.client import YandexDirectClient
        import owner_dashboard
        days = int(self.path.partition("=")[2] or 30)
        try:
            token = (folder / "yandex-direct-token").read_text().strip()
            login = (folder / "aidirectolog-login").read_text().strip()
            if not re.fullmatch(r"[a-zA-Z0-9._-]{1,80}", login):
                raise ValueError
            rows = YandexDirectClient(token, login).get_campaigns(
                ["Id", "Name", "State"])["result"]["Campaigns"]
        except Exception:
            return self.reply("Директ недоступен".encode(), 502)
        self.reply(owner_dashboard.render(login, token, rows, days, self.command == "POST"))

    def is_owner_page(self):
        return re.fullmatch(r"/owner/client(?:[?]id=[1-9][0-9]{0,15})?",self.path) or self.path in ("/owner/morning", "/owner/sales", "/owner/crm", "/owner/autotarget", "/owner/autotarget/log", "/owner/creatives", "/owner/center", "/owner/business", "/owner/market", "/owner/week", "/owner/telegram", "/owner/history", "/owner/insights") or re.fullmatch(r"/owner/(?:[?]days=(7|14|30|90))?", self.path)

    def do_GET(self):
        if self.is_owner_page():
            return self.owner()
        if self.authorized():
            super().do_GET()

    def do_POST(self):
        if self.is_owner_page():
            return self.owner()
        if not self.authorized():
            return
        if self.path not in ("/", "/monthly", "/export", "/check", "/audit") and self.path not in self.services:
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
