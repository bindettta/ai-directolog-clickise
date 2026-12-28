"""One read-only Direct Reports export per invocation."""
import csv
import datetime as dt
import io
import json
import time
from urllib.request import Request, urlopen
from integrations.config import secret


def parse(body):
    rows = []
    for row in csv.DictReader(io.StringIO(body), delimiter="\t"):
        rows.append((dt.date.fromisoformat(row["Date"]),
                     row["CampaignName"] + " · " + row["CampaignId"],
                     float(row["Cost"]), int(row["Clicks"])))
    if not rows or len(rows) > 2000 or len({r[1] for r in rows}) > 50:
        raise ValueError("Пустой отчёт или превышены 2000 строк / 50 кампаний. Уточните период.")
    return rows


def load(start, end):
    params = dict(SelectionCriteria=dict(DateFrom=start, DateTo=end),
                  FieldNames=["Date","CampaignId","CampaignName","Cost","Clicks"],
                  ReportName="Campaign performance "+start+" "+end, ReportType="CAMPAIGN_PERFORMANCE_REPORT",
                  DateRangeType="CUSTOM_DATE", Format="TSV", IncludeVAT="YES", IncludeDiscount="NO")
    headers = {"Authorization":"Bearer "+secret("YANDEX_DIRECT_OAUTH_TOKEN"),
               "Client-Login":secret("YANDEX_DIRECT_CLIENT_LOGIN"), "Accept-Language":"ru",
               "Content-Type":"application/json", "returnMoneyInMicros":"false",
               "skipReportHeader":"true", "skipReportSummary":"true"}
    req = Request("https://api.direct.yandex.com/json/v5/reports",
                  data=json.dumps({"params":params}).encode(), headers=headers)
    for _ in range(5):
        with urlopen(req, timeout=60) as response:
            if response.status == 200:
                return parse(response.read().decode("utf-8-sig"))
            if response.status not in (201,202):
                raise RuntimeError("Неожиданный статус отчёта")
            time.sleep(min(60, max(1,int(response.headers.get("retryIn",10)))))
    raise TimeoutError("Отчёт ещё формируется")
