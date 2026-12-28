"""Google PSI v5. Only submit public landing URLs on explicit request."""
from datetime import datetime, timezone
import json
from urllib.parse import urlsplit, urlencode
from urllib.request import urlopen


def fetch(url, mode):
    query = urlencode(dict(url=url, strategy=mode, category="performance", locale="ru"))
    with urlopen("https://www.googleapis.com/pagespeedonline/v5/runPagespeed?" + query,
                 timeout=60) as response:
        return json.load(response)["lighthouseResult"]


def check(url, version, request=fetch):
    report = {"Адрес": url, "Версия": version, "UTC": datetime.now(timezone.utc).isoformat(),
              "Статус": "Проверка не завершена. До запуска нужны оба отчёта."}
    parsed = urlsplit(url)
    if parsed.query or parsed.fragment or parsed.username is not None:
        report["Ошибка"] = "Укажите публичный адрес без параметров, логина и фрагмента."
        return report
    done = 0
    for mode in ("mobile", "desktop"):
        try:
            result = request(url, mode)
            score = result["categories"]["performance"]["score"]
            if result.get("runtimeError") or type(score) not in (int, float) or not 0 <= score <= 1:
                raise ValueError
            row = {"Performance": round(score*100), "Конечный URL": result["finalUrl"]}
            for name, key in [("LCP, мс", "largest-contentful-paint"),
                              ("CLS", "cumulative-layout-shift"), ("TBT, мс", "total-blocking-time")]:
                row[name] = result["audits"][key]["numericValue"]
                if type(row[name]) not in (float, int) or not row[name] >= 0:
                    raise ValueError
            report[mode] = row
            done += 1
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            report[mode] = "Нет полного отчёта. Проверьте вручную на https://pagespeed.web.dev/"
    if done == 2:
        report["Статус"] = "Оба замера получены. Сверьте адреса, проверьте конверсию и согласуйте запуск."
    return report
