"""One Direct export per request. No disk storage or external services."""
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from email.parser import BytesHeaderParser
from html import escape
from io import BytesIO
import re
from xml.etree import ElementTree as ET
from zipfile import ZipFile, BadZipFile
import zlib

import audit_model
import audit_trends
from demand import report
from review import norm

LIMIT = 8 * 1024 * 1024
FORM = """<details id="audit"><summary>Аудит кампании по отчёту Excel</summary>
<p>Выгрузите из Директа поисковые запросы или площадки РСЯ за один период.
Для сравнения групп добавьте «Название группы» и «№ Группы». Выберите цели отправки форм или другие целевые действия. Нужны № кампании, расход в ₽, клики и конверсии. Для РСЯ добавьте тип условия показа.
Один лист, до 8 МБ и 75 000 строк с заголовками. Файл не сохраняется.</p>
<form action="/audit" method="post" enctype="multipart/form-data" target="_blank" rel="noopener">
<label>Продукт или бренд<input name="product" required maxlength="120" placeholder="Например, NOVA RP"></label>
<label>История изменений и внешних событий (необязательно)
<textarea name="events" maxlength="1500" placeholder="Дата, номер кампании, что изменилось. Без персональных данных"></textarea></label>
<p>Для разбора по неделям добавьте в Excel столбец «День». История видна только в этом отчёте и не передаётся модели.</p>
<fieldset><legend>Цели и экономика</legend>
<label><input name="checked" type="checkbox" value="yes">Сверил цели в Директе и проверил тестовую отправку. Для анализа с ИИ требуется подтверждение.</label>
<p>Для расчёта порога окупаемости заполните все три поля или оставьте их пустыми. Маржа до рекламы учитывает переменные затраты. Расчёт общий для всех кампаний файла.</p>
<label>Средний чек, ₽<input name="ticket" type="number" step="0.01" min="0.01" max="999999999"></label>
<label>Маржа до рекламы, %<input name="margin" type="number" step="0.01" min="0" max="100"></label>
<label>Доля уникальных заявок, дошедших до продажи, %<input name="sale" type="number" step="0.01" min="0" max="100"></label>
<label>Предел CPL, ₽<input name="cpl" type="number" min="1" max="999999999"></label>
<label>Предел CPQL, ₽<input name="cpql" type="number" min="1" max="999999999"></label>
<label>Из CRM за тот же период, по одной кампании в строке. Номер кампании, уникальные заявки, квалифицированные заявки через пробел. Если качество неизвестно, пропустите последнее число.
<textarea name="crm" maxlength="4000" placeholder="123456 12 5"></textarea></label>
<p>Пределы общие для файла. Сверьте атрибуцию и полноту расходов. Данные CRM остаются в локальном расчёте.</p></fieldset>
<label>Отчёт Директа<input type="file" name="report" accept=".xlsx" required></label>
<button>Открыть аудит в новой вкладке</button></form></details>"""


def form(enabled):
    if not enabled:
        return FORM
    return FORM.replace("</form>", """<p>Дополнительно для одной кампании. Модель получит канал,
суммарные расходы, клики и конверсии по сегментам и число аномальных строк.
По умолчанию один платный запрос по тарифу провайдера. Файл, бренд, номера кампаний,
площадки и тексты запросов не передаются.</p>
<label><input type="checkbox" name="review" value="yes">При рекомендациях по расходам или отключениям передать агрегаты и ответ первой модели Claude Opus 5.6 для проверки. Возможен второй платный запрос.</label>
<button formaction="/audit-ai">Открыть аудит с ИИ</button></form>""")


def parts(headers, body):
    boundary = headers.get_boundary()
    if headers.get_content_type() != "multipart/form-data" or not boundary or len(boundary) > 70:
        raise ValueError
    start, *parts_list, end = body.split(b"--" + boundary.encode("ascii"), 12)
    if not 2 <= len(parts_list) <= 11 or start or end.rstrip() != b"--":
        raise ValueError
    fields = {}
    for part in parts_list:
        head, value = part.split(b"\r\n\r\n", 1)
        if len(head) > 4096 or not value.endswith(b"\r\n"):
            raise ValueError
        meta = BytesHeaderParser().parsebytes(head.strip())
        name = meta.get_param("name", header="content-disposition")
        if name == "report" and not (meta.get_filename() or "").lower().endswith(".xlsx"):
            raise ValueError
        if name in fields:
            raise ValueError
        fields[name] = value[:-2]
    product = fields["product"].decode().strip()
    if not 0 < len(product) <= 120 or len(fields["report"]) > LIMIT:
        raise ValueError
    events = fields.get("events", b"").decode()
    if len(events)>1600:
        raise ValueError
    return product, fields["report"], events, fields.get("checked") == b"yes", economics(fields), fields.get("review") == b"yes"


class InputError(ValueError):
    pass


def economics(fields):
    limits = []
    for key in ("cpl", "cpql"):
        value = fields.get(key, b"").strip()
        if value and not re.fullmatch(rb"[1-9][0-9]{0,8}", value):
            raise InputError("Пределы CPL и CPQL задайте в целых рублях от 1 до 999999999.")
        limits.append(int(value) if value else None)
    values = [fields.get(k, b"").strip() for k in ("ticket", "margin", "sale")]
    if any(values):
        if not all(re.fullmatch(rb"[0-9]{1,9}([.,][0-9]{1,2})?", v) for v in values):
            raise InputError("Заполните чек, маржу и долю продаж с точностью до сотых.")
        ticket, margin, sale = [Decimal(v.decode().replace(",", ".")) for v in values]
        if not 0 < ticket <= 999999999 or margin > 100 or sale > 100:
            raise InputError("Проверьте чек и проценты от 0 до 100.")
        ceiling = (ticket * margin * sale / 10000).quantize(Decimal("0.01"), rounding="ROUND_DOWN")
        limits.append(ceiling)
    crm = {}
    raw = fields.get("crm", b"")
    if len(raw) > 4000:
        raise InputError("Сократите данные CRM до 4000 символов.")
    for line in raw.decode().splitlines():
        if not line.strip():
            continue
        parts = line.split()
        if (len(parts) not in (2, 3) or not re.fullmatch(r"[0-9]{1,20}", parts[0])
                or parts[0] in crm or any(not re.fullmatch(r"[0-9]{1,9}", n) for n in parts[1:])):
            raise InputError("Укажите один номер кампании на строку и одно или два целых количества через пробел.")
        counts = list(map(int, parts[1:]))
        if len(counts) == 2 and counts[1] > counts[0]:
            raise InputError("Квалифицированных заявок больше, чем уникальных. Проверьте CRM.")
        crm[parts[0]] = counts
    return limits, crm


def lead_report(rows, limits, counts):
    cost = sum(Decimal(r["Расход, ₽"].replace(",", ".")) for r in rows)
    clicks = sum(Decimal(r["Клики"].replace(",", ".")) for r in rows)
    lines = []
    if len(limits) == 3:
        ceiling = limits[2]
        effective = min(limits[0], ceiling) if limits[0] is not None else ceiling
        lines.append(f"Порог CPL по марже — {ceiling} ₽ (чек × доля маржи × доля продаж). "
                     "На пороге маржа уходит на рекламу. Для прибыли нужен запас. "
                     f"Для сравнения принят предел {effective} ₽.")
        if not counts or not counts[0] or cost >= effective * counts[0]:
            lines.append("Не увеличивайте бюджет до проверки заявок и экономики.")
        limits = [effective, limits[1]]
    for i, label in enumerate(("CPL", "CPQL")):
        limit = limits[i]
        if i >= len(counts):
            lines.append(label + " — нет данных CRM")
            continue
        n = counts[i]
        line = f"{label} по CRM · {n} шт. · " + (f"{cost/n:.2f} ₽" if n else "нет заявок для расчёта")
        if limit is not None:
            line += f" · предел {limit} ₽"
            if n:
                line += " · в пределах" if cost <= n * limit else " · выше предела"
                if clicks:
                    line += f" · ориентир средней цены клика при той же конверсии {limit*n/clicks:.2f} ₽"
            elif cost >= limit:
                line += " · проверьте атрибуцию и запросы до увеличения бюджета"
        lines.append(line)
    return "<article>" + "<br>".join(lines) + "</article>"


def elements(book, path, tag):
    parser = ET.XMLPullParser(events=("end",))
    tail = b""
    count = 0
    with book.open(path) as stream:
        while chunk := stream.read(65536):
            probe = tail + chunk
            count += chunk.count(b"<")
            if b"\x00" in probe or b"<!DOCTYPE" in probe or b"<!ENTITY" in probe or count > (9000000 if tag == "row" else 950000):
                raise ValueError
            tail = probe[-10:]
            parser.feed(chunk)
            for _, node in parser.read_events():
                if node.tag.split("}")[-1] == tag:
                    yield node
                    node.clear()
        parser.close()


def read_rows(data):
    with ZipFile(BytesIO(data)) as book:
        names = book.namelist()
        if (len(names) > 100 or sum(i.file_size for i in book.infolist()) > 90*1024*1024
                or [n for n in names if re.fullmatch(r"xl/worksheets/[^/]+\.xml", n)]
                != ["xl/worksheets/sheet1.xml"]):
            raise ValueError
        strings = []
        if "xl/sharedStrings.xml" in names:
            for item in elements(book, "xl/sharedStrings.xml", "si"):
                strings.append("".join(item.itertext()))
        header = {}
        period = ""
        required = {"№ Кампании", "Расход, ₽", "Клики", "Конверсии"}
        for i, row in enumerate(elements(book, "xl/worksheets/sheet1.xml", "row")):
            if i >= 75000:
                raise ValueError
            cells = {}
            for cell in row.findall("{*}c"):
                col = re.sub(r"\d+$", "", cell.attrib["r"])
                if header and col != "A" and col not in header:
                    continue
                value = cell.findtext("{*}v", "")
                if cell.get("t") == "s":
                    value = strings[int(value)]
                elif cell.get("t") == "inlineStr":
                    value = "".join(cell.itertext())
                if len(value) > 4096:
                    raise ValueError
                cells[col] = value.strip()
            if not header:
                if cells.get("A", "").startswith("Период"):
                    period = cells["A"][:100]
                labels = set(cells.values())
                if required <= labels:
                    if "Поисковый запрос" not in labels and not {"Название площадки", "Тип условия показа"} <= labels:
                        raise ValueError
                    keep = required | {"Тип устройства", "Тип стратегии", "Можно запретить площадку", "Название группы", "№ Группы", "День", "Поисковый запрос", "Название площадки", "Тип условия показа",
                                       "Тип площадки", "Упоминания брендов в запросах", "Категория запроса"}
                    header = {k:v for k,v in cells.items() if v in keep}
                continue
            if not any(cells.values()) or cells.get("A") == "Итого":
                continue
            result = {v:cells.get(k,"") for k,v in header.items()}
            if not result["№ Кампании"].isdigit() or len(result["№ Кампании"]) > 20:
                raise ValueError
            if "Поисковый запрос" not in result and result.get("Тип площадки", "Сети") != "Сети":
                raise ValueError
            for key in ("Расход, ₽", "Клики", "Конверсии"):
                if not re.fullmatch(r"\d{1,15}([.,]\d{1,10})?", result[key]):
                    raise ValueError
            yield result, period


def cpa_sensitivity(cost, goals, anomalies):
    """Compare fixed spend scenarios, without assuming independent leads."""
    if anomalies:
        return "Сначала проверьте повторные события и состав целей. Сравнение CPA отложено."
    if not goals:
        return "CPA пока не определён. Проверьте задержку учёта, звонки и формы до отключения рекламы."
    if not cost:
        return "Расход нулевой. Сверьте выгрузку расходов до оценки CPA."
    lower = (f"CPA составит {cost/(goals-1):.2f} ₽ (+{100/(goals-1):.1f}%)"
             if goals > 1 else "конверсий не останется, CPA определить нельзя")
    return (f"Если исключить одно событие как дубль, {lower}. "
            f"Если добавится одно запоздалое событие, CPA составит {cost/(goals+1):.2f} ₽. "
            "Оба расчёта предполагают тот же расход. Перед увеличением бюджета сверьте заявки с CRM.")


def conclusion(channel, items, anomalies):
    """Prioritize checks within a campaign, without inferring lead quality."""
    search = channel == "Поиск"
    steps = []
    if anomalies:
        steps.append(f"<b>Сверить учёт целей.</b> Строк, где конверсий больше, чем кликов — {anomalies}. "
                     "Разделите цели и проверьте повторные события до оценки цены обращения.")
    totals = defaultdict(lambda: [0, 0, 0])
    labels = {}
    segments = defaultdict(lambda: [0, 0])
    hidden = 0
    for _, _, group, term, cost, clicks, goals, *_ in items:
        segments[group][0] += cost
        segments[group][1] += goals
        key = norm(term) if search else term.strip().casefold()
        if not key:
            hidden += cost
            continue
        labels.setdefault(key, term)
        stats = totals[key]
        stats[0] += cost
        stats[1] += clicks
        stats[2] += goals
    if hidden:
        field = "запроса" if search else "площадки"
        steps.append(f"<b>Проверить детализацию.</b> Расход без названия {field} — {hidden:.2f} ₽. "
                     "Сверьте исходную выгрузку перед исключениями.")
    spend = sum(v[0] for v in segments.values())
    pending = sorted(((cost, clicks, key) for key, (cost, clicks, goals) in totals.items()
                      if cost and not goals), reverse=True)
    if pending:
        amount = sum(v[0] for v in pending)
        action = ("Сверьте смысл запроса с объявлением и страницей." if search else
                  "Проверьте условия показа на каждой площадке до её отключения.")
        examples = "".join(f"<li>{escape(labels[key])} · {cost:.2f} ₽ · кликов {clicks}</li>"
                           for cost, clicks, key in pending[:3])
        steps.append(f"<b>Проверить расход без конверсий.</b> {amount:.2f} ₽ "
                     f"({amount / spend:.1%} расхода кампании). Начните с самых дорогих позиций."
                     f"<ul>{examples}</ul>{action} Дождитесь окончания срока атрибуции.")
    if not any(v[1] for v in segments.values()):
        steps.insert(0, "<b>Проверить сбор данных.</b> " + (
            "Нет расхода. Сверьте период и наличие показов." if not spend else
            "Нет конверсий. Проверьте выбранную цель в Метрике и прохождение тестовой заявки или события."))
    else:
        group, (cost, goals) = max(segments.items(), key=lambda pair: pair[1][1])
        steps.append(f"<b>Сверить качество конверсий.</b> Больше всего событий в сегменте "
                     f"«{escape(group)}» — {goals}, CPA {cost/goals:.2f} ₽. "
                     "Перед ростом бюджета сравните уникальные целевые действия по сегментам.")
    return ('<section id="priorities-' + items[0][0] + '"><h3>Что проверить в первую очередь</h3><ol>'
            + "".join(f"<li>{step}</li>" for step in steps) + "</ol></section>")


def group_table(rows):
    totals = defaultdict(lambda: [Decimal(0), Decimal(0), Decimal(0)])
    if not any(row.get("Название группы") or row.get("№ Группы") for row in rows):
        return ""
    for row in rows:
        key = (row.get("Название группы") or "Без названия", row.get("№ Группы", ""))
        for i, field in enumerate(("Расход, ₽", "Клики", "Конверсии")):
            totals[key][i] += Decimal(row[field].replace(",", "."))
    parts = ['<details><summary>Группы по расходу</summary>',
             '<p>CPA — цена события по выбранным целям. Для расчёта CPL проверьте цели и исключите повторные обращения.</p>',
             '<div style="overflow:auto"><table><tr><th>Группа</th><th>Расход, ₽</th>'
             '<th>Клики</th><th>Конверсии</th><th>CR, %</th><th>CPA, ₽</th></tr>']
    for (name, number), (cost, clicks, goals) in sorted(totals.items(), key=lambda item: -item[1][0]):
        cr = f"{100 * goals / clicks:.2f}" if clicks else "—"
        cpa = f"{cost / goals:.2f}" if goals else "—"
        label = name + (f" · № {number}" if number else "")
        parts.append(f"<tr><td>{escape(label)}</td><td>{cost:.2f}</td><td>{clicks:g}</td>"
                     f"<td>{goals:g}</td><td>{cr}</td><td>{cpa}</td></tr>")
    return "".join(parts) + "</table></div></details>"


def comparisons(rows):
    parts = []
    if "Название площадки" in rows[0] and "Тип площадки" not in rows[0]:
        parts.append("<p>Тип площадки отсутствует. Принадлежность к РСЯ не подтверждена.</p>")
    for field in ("Тип условия показа", "Тип устройства", "Категория запроса", "Тип стратегии", "Можно запретить площадку"):
        if field not in rows[0]:
            continue
        totals = defaultdict(lambda: [Decimal(0), 0, 0])
        for row in rows:
            stats = totals[row[field] or "Не указано"]
            for i, key in enumerate(("Расход, ₽", "Клики", "Конверсии")):
                stats[i] += Decimal(row[key].replace(",", "."))
        parts.append(f'<details><summary>{field}</summary><div style="overflow:auto"><table>'
                     '<tr><th>Сегмент</th><th>Расход ₽</th><th>Клики</th><th>CPC ₽</th><th>Конверсии</th><th>CPA ₽</th></tr>')
        for name, (cost, clicks, goals) in sorted(totals.items(), key=lambda t: -t[1][0]):
            cpc = f"{cost/clicks:.2f}" if clicks else "—"
            cpa = f"{cost/goals:.2f}" if goals else "—"
            parts.append(f"<tr><td>{escape(name)}</td><td>{cost:.2f}</td><td>{clicks:g}</td>"
                         f"<td>{cpc}</td><td>{goals:g}</td><td>{cpa}</td></tr>")
        parts.append("</table></div></details>")
    if parts:
        parts.insert(0, "<h3>Сравнение внутри кампании</h3><p>Это разные разрезы одного расхода. Не складывайте таблицы. "
                     "Сверьте качество заявок и сроки атрибуции до корректировок. CPC не показывает заданную ставку.</p>")
    return "".join(parts)


def render(product, data, events="", checked=False, economy=None, review=False, *, ai=False):
    rows = list(read_rows(data))
    if not rows:
        raise ValueError
    raw = defaultdict(list)
    anomalies = defaultdict(int)
    for row, _ in rows:
        raw[row["№ Кампании"]].append(row)
        if Decimal(row["Конверсии"].replace(",", ".")) > Decimal(row["Клики"].replace(",", ".")):
            anomalies[row["№ Кампании"]] += 1
    limits, crm = economy or ([None, None], {})
    if crm.keys() - raw.keys():
        raise InputError("В CRM указан номер кампании, которого нет в файле.")
    groups = defaultdict(list)
    for entry in report(product, (r for r, _ in rows)):
        groups[entry[:2]].append(entry)
    html = ['''<!doctype html><html lang="ru"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Аудит Директа</title>
<style>body{font:16px/1.5 system-ui;color:#162946;max-width:850px;margin:auto;padding:18px;overflow-wrap:anywhere}
article,details{padding:14px;background:#eff5fc;border-radius:12px;margin:12px 0}
table{border-collapse:collapse;width:100%;text-align:right}td,th{padding:8px;white-space:nowrap;border-bottom:1px solid #ddd}td:first-child,th:first-child{text-align:left}summary{cursor:pointer;color:#174c95}li{margin:12px 0}h1{font-size:26px}</style>
<a href="/#audit">Другой отчёт</a>''', f'<h1>Аудит · {escape(product)}</h1>',
            escape(rows[0][1]), f' · Строк в отчёте — {len(rows)}',
            '<p>Суммы по строкам могут отличаться от итога из-за округления. Конверсии могут включать несколько целей. Изменений в Директе нет.</p>']
    if len(groups) > 1:
        html.append(f'<article>В отчёте несколько кампаний или каналов — {len(groups)}. '
                    'Показатели разделены по номеру и каналу. Не приписывайте общий CPA одной кампании. '
                    'Перед сложением выгрузок проверьте пересечения по номеру и датам.</article>')
    def metrics(items):
        cost, clicks, goals = (sum(x[i] for x in items) for i in (4,5,6))
        cpa = f"{cost/goals:.2f} ₽" if goals else "—"
        return f"{cost:.2f} ₽ · кликов {clicks} · конверсий {goals} · CPA {cpa}"
    for (number, channel), items in groups.items():
        html.append(f"<h2>{channel} · № {number}</h2><article>{metrics(items)}</article>")
        sensitivity = cpa_sensitivity(sum(x[4] for x in items), sum(x[6] for x in items), anomalies[number])
        html.append(f"<article><b>Как одно событие влияет на CPA</b><br>{sensitivity}</article>")
        if not checked:
            html.append("<strong>Цели не подтверждены. Сверьте выбранные события и дубли. CPA пока отражает только события. Запрос к ИИ не отправлен.</strong>")
        if economy:
            html.append(lead_report(raw[number], limits, crm.get(number, [])))
        html.append(comparisons(raw[number]))
        html.append(group_table(raw[number]))
        html.append(audit_trends.render(raw[number], events))
        html.append(conclusion(channel, items, anomalies[number]))
        if channel == "Поиск":
            html.append('<details><summary>Как выбрать объём трафика при ручных ставках</summary>'
                        '<p>Учитывайте нишу и экономику проекта. Ориентир средней цены клика равен '
                        'допустимому CPL, умноженному на долю кликов с уникальной заявкой. '
                        'Сначала исключите повторы звонков и форм. Ставка в аукционе может отличаться.</p>'
                        '<p>Если верхние позиции слишком дороги, согласуйте тест на более низких позициях. '
                        'Сравните цену, объём и качество заявок за сопоставимые периоды.</p></details>')
        if ai and checked:
            if len(groups) != 1:
                note = "Для ИИ выберите одну кампанию. Запрос не отправлен."
            else:
                try:
                    note = audit_model.analyze(channel, items, anomalies[number], review=review)
                except (RuntimeError, ValueError, TypeError, LookupError, OSError, AttributeError):
                    note = "Ответ модели получить не удалось. Локальный аудит доступен. Повторный запрос может быть платным."
            html.append('<h3>Гипотезы ИИ · требуют проверки</h3><article style="white-space:pre-wrap">'
                        + escape(note) + '</article>')
        html.append("<h3>Детализация по сегментам</h3>")
        buckets = defaultdict(list)
        for x in items:
            buckets[x[2]].append(x)
        for label, subset in buckets.items():
            html.append(f"<details><summary>{escape(label)} · {metrics(subset)}</summary><ol>")
            for x in subset:
                html.append(f"<li><b>{escape(x[3] or 'Без названия')}</b><br>{metrics([x])}<br>{escape(x[-1])}</li>")
            html.append("</ol></details>")
    return "".join(html).encode()


def upload(headers, body, *, ai=False):
    try:
        return 200, render(*parts(headers, body), ai=ai)
    except InputError as error:
        return 400, ('<meta charset="utf-8">' + escape(str(error)) + ' <a href="/#audit">Вернуться</a>').encode()
    except (ValueError, KeyError, IndexError, BadZipFile, InvalidOperation, ET.ParseError,
            RuntimeError, EOFError, zlib.error, LookupError, OverflowError):
        return 400, ('<meta charset="utf-8">Не удалось прочитать отчёт. Проверьте формат XLSX, один лист, '
                     'столбцы и числовые значения. Выберите выгрузку запросов или площадок РСЯ. '
                     '<a href="/#audit">Повторить</a>').encode()
