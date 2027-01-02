"""Owner-only comparison by numeric campaign ID and identical date ranges."""
from decimal import Decimal, ROUND_HALF_UP
import re
import performance
import owner_metrika as met


def goal_price(cost, hits):
    return (Decimal(str(cost)) / Decimal(str(hits))).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP)


def combine(stats, result):
    if stats is None:
        raise TimeoutError
    if result.get("total_rows", 0) > len(result["data"]) or result.get("total_rows_rounded"):
        raise ValueError("Incomplete report")
    traffic = {}
    for item in result["data"]:
        key = str(item["dimensions"][0].get("id"))
        if key.isdecimal() and int(key) in stats:
            if int(key) in traffic:
                raise ValueError("Ambiguous ID")
            traffic[int(key)] = item["metrics"]
    rows = []
    for key, (_, clicks, cost) in sorted(stats.items(), key=lambda p: -p[1][2]):
        visits, hits = traffic.get(key, (None, None))
        hint = ""
        if visits is None or hits is None:
            hint = "Нет сопоставленных данных"
        elif hits == 0 and cost > 0 and not result.get("sampled"):
            hint = "Есть расход без достижений. Проверьте цель и трафик"
        rows.append([key, float(cost), clicks, visits, hits,
                     float(goal_price(cost, hits)) if hits else None, hint])
    return dict(rows=rows, matched=len(traffic), sampled=result.get("sampled", False))


def read(data, folder, dates):
    login = (folder / "aidirectolog-login").read_text().strip()
    if not re.fullmatch(r"[a-zA-Z0-9._-]{1,80}", login):
        raise ValueError
    token = (folder / "yandex-direct-token").read_text().strip()
    counter, goal = map(met.identifier, (data["counter"], data["goal"]))
    access = met.access_token(folder)
    if not access:
        return {"error":"Нет доступа к Метрике"}
    reports = []
    for start, end in dates:
        stats = performance.campaign_stats(login, str(start), str(end), token)
        if stats is None:
            return {"error":"Директ готовит отчёт. Повторите через минуту."}
        result = met.get(access, "stat/v1/data", ids=counter, date1=start, date2=end,
                         metrics=f"ym:s:visits,ym:s:goal{goal}reaches",
                         dimensions="ym:s:lastDirectClickOrder", accuracy="full", limit=10000)
        report = combine(stats, result)
        report["dates"] = f"{start} — {end}"
        reports.append(report)
    return reports
