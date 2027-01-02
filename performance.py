"""Read-only reports. Never join site totals to campaign conversions."""
import csv
import json
import re
from datetime import date, timedelta
from decimal import Decimal
from html import escape
from urllib.parse import urlencode
from urllib.request import Request, build_opener, HTTPRedirectHandler
from integrations.config import secret
import projects


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def read(req):
    with build_opener(NoRedirect).open(req, timeout=15) as response:
        if response.status in (201, 202):
            return None
        raw = response.read(4000001)
        if response.status != 200 or len(raw) > 4000000:
            raise ValueError
        length = response.headers.get("Content-Length")
        if length is not None and len(raw) != int(length):
            raise ValueError("Неполный ответ сервера")
        return raw.decode("utf-8-sig")


def campaign_stats(login, start, end, token):
    fields = ["CampaignId", "Impressions", "Clicks", "Cost"]
    params = dict(SelectionCriteria=dict(DateFrom=start, DateTo=end), FieldNames=fields,
                  ReportName=f"Clickise {start} {end}", ReportType="CAMPAIGN_PERFORMANCE_REPORT",
                  DateRangeType="CUSTOM_DATE", Format="TSV", IncludeVAT="YES", IncludeDiscount="NO")
    req = Request("https://api.direct.yandex.com/json/v5/reports",
                  data=json.dumps(dict(params=params)).encode(), headers={
                      "Authorization": "Bearer " + token,
                      "Client-Login": login, "Content-Type": "application/json",
                      "processingMode": "auto", "returnMoneyInMicros": "false",
                      "skipReportHeader": "true", "skipReportSummary": "true"})
    raw = read(req)
    if raw is None:
        return None
    rows = csv.DictReader(raw.splitlines(), delimiter="\t")
    if rows.fieldnames != fields:
        raise ValueError
    stats = {}
    for row in rows:
        if (None in row or any(not re.fullmatch(r"[0-9]+", row[k] or "") for k in fields[:3])
                or not re.fullmatch(r"[0-9]+(?:[.][0-9]+)?", row["Cost"] or "")):
            raise ValueError("Некорректная строка отчёта Директа")
        campaign, views, clicks = [int(row[k]) for k in fields[:3]]
        cost = Decimal(row["Cost"])
        if not cost.is_finite() or min(cost, views, clicks, campaign) < 0:
            raise ValueError
        if campaign in stats:
            raise ValueError
        stats[campaign] = (views, clicks, cost)
    return stats


def direct(login, start, end):
    stats = campaign_stats(login, start, end, secret("YANDEX_DIRECT_OAUTH_TOKEN"))
    if stats is None:
        return "Отчёт ещё формируется. Повторите запрос за тот же период позже."
    body = []
    for campaign, (views, clicks, cost) in stats.items():
        cpc = f"{cost / clicks:.2f}" if clicks else "—"
        body.append(f"<tr><td>{campaign}</td><td>{views}</td><td>{clicks}</td><td>{cost:.2f}</td><td>{cpc}</td></tr>")
    return ("<h2>Директ · с НДС, валюта кабинета</h2><table><tr><th>ID кампании</th><th>Показы</th>"
            "<th>Клики</th><th>Расход</th><th>CPC</th></tr>" + "".join(body) + "</table>") if body else "За период нет данных."


def site_totals(login, start, end):
    counter = json.loads(secret("CLICKISE_COUNTERS"))[login]
    if not re.fullmatch(r"[1-9][0-9]{0,11}", str(counter)):
        raise ValueError
    query = urlencode(dict(ids=counter, date1=start, date2=end, metrics="ym:s:visits,ym:s:users", accuracy="full"))
    req = Request("https://api-metrika.yandex.net/stat/v1/data?" + query,
                  headers={"Authorization": "OAuth " + secret("YANDEX_METRIKA_TOKEN")})
    data = json.loads(read(req))
    visits, users = data["totals"]
    return int(visits), int(users), bool(data.get("sampled"))


def metrika(login, start, end):
    visits, users, sampled = site_totals(login, start, end)
    counter = json.loads(secret("CLICKISE_COUNTERS"))[login]
    note = " Выборочные данные." if sampled else ""
    return (f"<h2>Метрика · счётчик {counter}</h2>Все источники за период. Визиты {int(visits)}, "
            f"посетители {int(users)}.{note} Для оценки рекламных заявок нужны цели и атрибуция.")


def page(values):
    login = values["account"]
    if login == "demo" or login not in projects.profiles():
        raise ValueError
    days = int(values["days"])
    if days not in (7, 14, 30, 90):
        raise ValueError
    end = date.today() - timedelta(days=1)
    start = end - timedelta(days=days-1)
    report = {"direct": direct, "metrika": metrika}[values["source"]]
    result = report(login, str(start), str(end))
    return (f'<meta charset="utf-8"><h1>{escape(login)} · {start} — {end}</h1>{result}'
            '<p>Настройки не менялись. Вернитесь назад к проекту.</p>').encode()


def form(account):
    if account == "demo":
        return ""
    return f"""<form method="post" action="/performance" target="_blank">
    <input type="hidden" name="account" value="{escape(account)}">
    <label>Последние полные дни<select name="days"><option>7</option><option>14</option>
    <option selected>30</option><option>90</option></select></label>
    <button name="source" value="direct">Расходы Директа</button>
    <button name="source" value="metrika">Посещаемость Метрики</button></form>"""
