#!/usr/bin/env python3
"""Dependency-free first MVP: brief -> readiness audit -> draft plan."""
import json
import re
import direct_review
import moderation
import launch_flow
import price_policy
import review_gate
from pathlib import Path
VIDEO_STUDIO = Path(__file__).with_name("video_studio.html").read_text()
import performance
import monthly
import insights
import rsya_frames
import pagespeed
import xlsx_audit
from campaign_plan import assemble, network_review
from integrations.yandex_direct import search_plan
import preflight
import projects
from ad_fields import extensions, coverage
from versions import CONTROLS
from assistants import revision, demand, propose
from dataclasses import dataclass
from draft import build, diagnose, validate
from campaign_checks import RISKS, apply_price, risk_note
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs


@dataclass
class Brief:
    niche: str = ""
    website: str = ""
    geography: str = ""
    goal: str = ""
    budget: str = ""
    lead_definition: str = ""


FIELDS = {
    "niche": "Ниша", "website": "Сайт или посадочная страница",
    "geography": "География", "goal": "Цель кампании",
    "budget": "Бюджет на неделю, ₽", "lead_definition": "Определение лида",
}


QUESTIONS = {
    "niche": "Что именно продаём?",
    "website": "Куда ведём посетителя?",
    "geography": "В каких городах принимаете заказы?",
    "goal": "Что должен сделать посетитель?",
    "budget": "Сколько рублей готовы выделить на неделю?",
    "lead_definition": "Какая заявка считается целевой?",
}


def audit_brief(brief: Brief) -> dict:
    missing = [label for field, label in FIELDS.items() if not getattr(brief, field).strip()]
    errors = [] if missing else validate(brief)
    return {"ready": not missing and not errors, "missing": missing, "errors": errors}


def campaign_plan(brief: Brief) -> dict:
    return {
        "mode": "draft_only",
        "title": f"Черновой план: {brief.niche or 'новая кампания'}",
        "steps": [
            "Проверить посадочную страницу и соответствие цели",
            "Собрать и кластеризовать коммерческую семантику",
            "Подготовить группы объявлений и варианты текстов",
            "Настроить цели Метрики и правила оценки лида",
            "Согласовать черновик перед изменениями в кабинете",
        ],
        "safety_note": "План не создаёт и не изменяет кампании.",
    }


def esc(value: str) -> str:
    return (value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;").replace("'", "&#x27;"))


def semantic_review(qa):
    overlaps = qa.get("Пересечения групп", [])
    overlap_html = ""
    if overlaps:
        overlap_html = ("<details><summary>Пересечения групп · до 30 примеров</summary>"
                        "<p>Сверьте объявления и страницы. Перед исключением уточнения из общей группы "
                        "проверьте, что целевой запрос остаётся в другой группе.</p><ul>"
                        + "".join(f"<li>{esc(pair)}</li>" for pair in overlaps) + "</ul></details>")
    review_rows = "".join(f'<li>{esc(row["Фраза"])} · {esc(row["Тип спроса"])} · {esc(row.get("Готовность к покупке", "Уточнить"))} · {esc(row["Статус"])} · {esc(row["Причина"])} {esc(", ".join(row.get("Пересечения", [])))}</li>'
                          for row in qa["Разбор"] if row["Статус"] != "В плане")
    return f"<ul>{review_rows}</ul>{overlap_html}"


def creative_form(packet, draft):
    from creative_specs import GUIDE, COMPOSITION
    task = packet["Задание"]
    group = packet["Название"]
    audience = ", ".join(packet["Условия"][:4])[:180] if group != "Сайты конкурентов" else "люди, сравнивающие предложения"
    region = draft["Настройки для согласования"]["Регион"]
    title = f'{task["Продукт"][:100]} · {group} · {str(region)[:70]}'
    variants = draft.get("Варианты объявлений", [])
    ad = draft.get("Выбранное объявление") or next(iter(variants), {})
    prompt = (f'Квадратная реклама РСЯ. Продукт — {task["Продукт"][:180]}. Регион — {str(region)[:80]}. '
              f'Аудитория — {audience}. {task["Сюжет"]}. Цель — {str(task["Призыв"])[:100]}. ')
    for label in ("Бренд","Преимущество","Аудитория","Условия"):
        if task.get(label):
            prompt += f'{label} — {task[label][:120]}. '
    if task.get("Цена"):
        prompt += f'Подтверждённая цена — {task["Цена"]}. Не печатай её на фото. '
    if draft.get("Показ цены"):
        ad=next((v for v in variants if not v.get("Автовставка цены")),None)
    if ad:
        prompt += f'Смысл объявления — {ad["Заголовок"][:100]}. {ad["Текст"][:180]}. '
    prompt += ('Реалистичная фотография. Главный объект в центре, свободные края для кадрирования. '
               'Без надписей, логотипов, выдуманных скидок и цен.')
    prompt = prompt[:1500-len(COMPOSITION)-1] + " " + COMPOSITION
    return (f'<p>{esc(GUIDE)}</p><form method="post" action="/owner/creatives" target="_blank" rel="noopener">'
            f'<input type="hidden" name="prepare" value="{esc(title)}">'
            f'<label>Задание для изображения<textarea rows="6" name="prompt" maxlength="1500" required>{esc(prompt)}</textarea></label>'
            '<button>Открыть в генераторе · вход владельца</button>'
            '<p>Задание можно скопировать. Открытие генератора бесплатно.</p></form>')


def preview(draft):
    settings = draft["Настройки для согласования"]
    checks = draft["Перед запуском"]
    budget = " · ".join(f"{esc(channel)} {amount:,} ₽".replace(",", " ")
                        for channel, amount in settings["Бюджет на неделю, ₽"].items())
    structure = price_policy.summary(draft) + review_gate.panel(draft)
    for card in draft["Структура кампаний"]["Кампании"]:
        structure += f'<h4>{esc(card["Канал"])} · {card["На неделю"]} ₽ в неделю</h4>'
        if "Пробная сборка" in card:
            structure += f'<p>Пробная сборка Поиска · {esc(card["Пробная сборка"])}</p>'
        for group in card.get("Группы", []):
            candidate = group.get("Выбранное объявление ИИ на проверку")
            if candidate:
                structure += (f'<p><b>Выбранное объявление ИИ · {esc(group["Название"])}</b>'
                              f'<br>Совпала фраза «{esc(candidate["Запрос"])}»'
                              f'<br>{esc(candidate["Заголовок"])} — {esc(candidate["Текст"])}</p>')
            structure += (f'<details><summary>{esc(group["Название"])} · фраз {len(group["Фразы"])} · '
                          f'вариантов объявлений {len(group["Варианты"])}</summary>'
                          f'<p>{esc(", ".join(group["Фразы"]))}</p>'
                          f'<p>Быстрые ссылки · {len(group["Быстрые ссылки"])} · Уточнения · {len(group["Уточнения"])} · {esc(group["Параметры URL"])}</p>'
                          f'<p>{esc(group["Корректировки"])}</p>'
                          + "".join(f'<p>{esc(ad["Заголовок"])} — {esc(ad["Текст"])}</p>'
                                    for ad in group["Варианты"]) + "</details>")
        if card.get("Канал") == "РСЯ":
            structure += f'<p>Рекомендуем согласовать «{esc(card["Стратегия"])}» с оплатой {esc(card["Оплата"].lower())}. Проверьте цель Метрики.</p>'
        if "Параметры URL" in card:
            structure += f'<p>{esc(card["Параметры URL"])}</p>'
        for group in card.get("Группы РСЯ", []):
            structure += (f'<p><b>{esc(group["Название"])}</b> · '
                          f'{esc(", ".join(group["Условия"]) or "Нужно заполнить")}</p>')
        for packet in card.get("Пакет РСЯ для проверки", []):
            structure += (f'<details><summary>{esc(packet["Название"])} · регион {packet["Регион"]}</summary>'
                          f'<p>{esc(packet["Задание"]["Сюжет"])}</p><p>{esc(packet["Проверка"])}</p>'
                          f'<p>{esc(packet["Ссылка"])}</p>{creative_form(packet, draft)}</details>')
        if "Задания" in card:
            structure += f'<p>Заданий на креативы — {len(card["Задания"])}</p>'
    qa = draft["Контроль семантики"]
    ads = list(draft["Варианты объявлений"])
    if draft.get("Выбранное объявление"):
        ads.insert(0, draft["Выбранное объявление"])
    cards = ""
    for ad in ads:
        label = ("Выбор из предложений модели" if ad is draft.get("Выбранное объявление")
                 else ad["Сегмент"])
        cards += (f'<article><small>{esc(label)}</small><h3>{esc(ad["Заголовок"])}</h3>'
                  f'<p>{esc(ad["Текст"])}</p>{esc(", ".join(ad.get("Запросы", [])))}</article>')
    issues = list(dict.fromkeys(checks["Открытые вопросы"] + checks["Требуют проверки"]))
    items = "".join(f"<li>{esc(issue)}</li>" for issue in issues)
    details = "".join(f"<h3>{esc(k)}</h3><pre>{esc(v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, indent=2))}</pre>"
                      for k, v in draft.items())
    changes = draft.get("После изменения брифа", [])
    reminder = ("<aside><b>После изменения брифа</b><ul>" +
                "".join(f"<li>{esc(note)}</li>" for note in changes) + "</ul></aside>") if changes else ""
    packets = [card["Канал"] for card in draft["Структура кампаний"]["Кампании"]
               if card.get("Пакет Поиска для проверки") or card.get("Пакет РСЯ для проверки")]
    return (f'<section class="result" id="preview"><h2>Предпросмотр кампании</h2>{reminder}'
            f'<p>Локальные пакеты для проверки · {", ".join(packets) or "нет"}. Открытых вопросов · {len(checks["Открытые вопросы"])}. Отправки в Директ нет.</p>'
            f'<strong>{esc(draft["Проект"])} · {esc(draft["Регион"])}</strong>'
            f'<p>Спрос · {esc(draft["Срочность спроса"]["Категория"])}</p>'
            f'<p>На неделю · {budget}</p><p>{esc(checks["Статус"])}</p>'
            f'<p>Адрес перехода<br>{esc(settings["URL для проверки"])}</p>'
            f'<p>Поиск · {esc(settings["Стратегия для обсуждения"])}</p>'
            f'<p>Корректировки · {esc(settings["Корректировки"])}</p>'
            f'<h3>Структура кампаний</h3>{structure or "Бюджет пока не распределён."}'
            f'<h3>Контроль семантики</h3><p>В плане {qa["В плане"]} из {qa["Всего"]} · '
            f'Проверить {qa["Проверить"]} · Конфликты {qa["Конфликт"]} · Повторы {qa["Повтор"]}</p>'
            '<p>Готовность к покупке — гипотеза. При небольшом бюджете сначала проверьте горячий спрос. Для каждой группы сверьте объявление и посадочную страницу.</p>'
            f'{semantic_review(qa)}'
            f'<h3>Что проверить ({len(issues)})</h3><ul>{items}</ul>'
            f'<h3>Объявления · {esc(draft["Источник фраз"])}</h3>'
            f'<div class="grid">{cards or "Нет подходящих вариантов"}</div>'
            f'<details><summary>Все данные черновика</summary>{details}</details></section>')


def jury_sample():
    import secrets
    return dict(account="demo", project="Демо-"+secrets.token_hex(5), niche="ремонт велосипедов",
                website="https://example.test", geography="Новороссийск", goal="заявки",
                budget="10000", lead_definition="заявка с телефоном", share="60", region="970",
                phrases="ремонт велосипедов\nремонт велосипедов цена", rsya_terms="велосипеды")


def jury_example():
    from decision_math import calculate
    case=dict(before='8400',previous='12',spend='10500',current='10',limit='9000',
              pending='1',revenue='42000',variable='27000',other='1500')
    lines=calculate(case)
    inputs = "".join(f'<input type="hidden" name="{key}" value="{esc(value)}">' for key,value in jury_sample().items())
    return (f'<form method="post" action="/#preview" target="_blank" rel="noopener">{inputs}'
            '<button>Открыть пример Поиска и РСЯ в новой вкладке</button></form>'
            '<details><summary>Демо для жюри · проверка бюджета и окупаемости</summary>'
            '<p>Учебная кампания. Выручка 42 000 ₽, переменные затраты 27 000 ₽, прочий маркетинг 1 500 ₽. Лимит Директа 9 000 ₽.</p>'
            + ''.join('<p>'+esc(line)+'</p>' for line in lines)
            + '<p>Сначала сверить перерасход. Через день проверить заявки в CRM. '
              'Реклама не изменяется. <a href="/insights#report">Подготовить отчёт</a></p></details>')


def render(brief: Brief, result: str = "", extra=None, controls="", *, jury=False, services=()) -> bytes:
    extra = extra or {}
    account = extra.get("account", "demo")
    project = extra.get("project", "Основной")
    choices = "".join(f'<option {"selected" if x == account else ""}>{esc(x)}</option>'
                      for x in projects.profiles())
    options = "".join(f'<label>{label}<textarea name="{key}">{esc(extra.get(key, ""))}</textarea></label>' + (price_policy.form(extra) if key=="price" else "")
                      for key, label in [*launch_flow.FIELDS, *review_gate.FIELDS, ("phrases", "Фразы по одной на строку"), ("exclusions", "Минус-фразы по одной на строку"), ("benefit", "Подтверждённое преимущество"),
                         ("price", "Подтверждённая цена услуги, ₽ · целое число для всех групп. Оставьте пустым при разных тарифах"),
                         ("links", "Быстрые ссылки, до 8 строк. Заголовок | Описание | URL"),
                         ("callouts", "Уточнения по одному на строку, до 25 символов"),
                         ("share", "Доля Поиска, % от недельного бюджета. Остаток на РСЯ"),
                         ("approved_limits", "Согласованные исключения из брифа, по строке «Сегмент | Причина». Только для текущего проекта"),
                         ("candidate_limits", "Предложения на согласование, по строке «Сегмент | Причина»"),
                         ("segment_history", "История кабинета по сегментам, период, расход, качество заявок и продажи"),
                         ("rsya_terms", "РСЯ · Широкие темы ВЧ и СЧ, по одной в строке"),
                         ("rsya_sites", "РСЯ · Сайты конкурентов для подбора похожей аудитории, по одному в строке"),
                         ("rsya_interests", "РСЯ · Интересы из справочника Директа, по одному в строке"),
                         ("cpa", "Цена конверсии на Поиске, ₽"),
                         ("confirmed", "Цель проверена и есть статистика заявок? Да / нет"),
                         ("hours", "Дни, часы показов и часовой пояс"),
                         ("counter", "ID счётчика Метрики"), ("objective", "ID цели Метрики")])
    fields = "".join(
        f'<label>{label}<input name="{field}" value="{esc(getattr(brief, field))}" required></label>'
        for field, label in FIELDS.items() if field not in {"goal", "lead_definition"}
    )
    textareas = "".join(
        f'<label>{FIELDS[field]}<textarea name="{field}" required>{esc(getattr(brief, field))}</textarea></label>'
        for field in ("goal", "lead_definition")
    )
    external = """<button formnovalidate formaction="/verify">Проверить доступ к Директу без изменений</button>

<details><summary>Внешние сервисы • запросы могут быть платными</summary>
<p>Wordstat получит нишу и ID региона. Модель получит бриф, фразы и регламент с 40 правилами. Это увеличивает объём платного запроса. Используйте обезличенные данные. Результаты сохраняются в проекте. Добавьте нужные фразы кнопками и выберите объявление перед экспортом.</p>
<button formaction="/landing">Анализ HTML публичной HTTPS-страницы</button><p>Google получит адрес страницы. Указывайте только публичный URL без секретов.</p><button formaction="/pagespeed">Проверить PageSpeed перед запуском</button>
<button formaction="/demand">Запросить фразы Wordstat</button>
<button formaction="/suggest">Отправить бриф модели</button></details>""" if not jury else "<p>Тестовый режим · Внешние сервисы отключены. Проекты доступны всем участникам этого теста до перезапуска.</p>"
    if jury and services:
        external = "<p>Общий тестовый проект. Используйте обезличенные данные. Число запросов ограничено.</p>"
        if "/demand" in services:
            external += '<button formaction="/demand">Запросить фразы Wordstat</button> Передаются ниша и ID региона.<br>'
        if "/suggest" in services:
            external += '<button formaction="/suggest">Отправить бриф модели</button> Передаются бриф, фразы и регламент.'
    html = f"""<!doctype html><html lang="ru"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>AI-директолог</title>
<style>.result{{overflow-wrap:anywhere}}article{{background:white;padding:16px;border-radius:10px}}article h3{{color:#174c95;margin:6px 0}}.result summary{{cursor:pointer;padding:16px 0}}body{{font:16px system-ui;max-width:820px;margin:40px auto;padding:0 20px;background:#f7f7f5}}main{{background:#fff;padding:28px;border:1px solid #ddd;border-radius:14px}}h1{{margin-top:0}}.grid{{display:grid;grid-template-columns:1fr 1fr;gap:14px}}pre{{white-space:pre-wrap;overflow-wrap:anywhere}}.grid>*{{min-width:0}}label{{display:flex;flex-direction:column;gap:6px;margin-top:14px;font-weight:600}}input,textarea{{font:inherit;padding:10px;border:1px solid #bbb;border-radius:8px}}textarea{{min-height:70px}}button{{margin-top:18px;padding:11px 18px;background:#1f6feb;color:#fff;border:0;border-radius:8px;font-weight:700}}.result{{margin-top:24px;padding:18px;background:#eef4ff;border-radius:10px}}@media(max-width:650px){{.grid{{display:block}}}}</style>
<main><h1>AI-директолог</h1><p>Локальный черновик • Без запуска рекламы</p>
<p><a href="/insights#report" target="_blank" rel="noopener">Отчёт собственнику</a> · <a href="/insights#reviews" target="_blank" rel="noopener">Анализ отзывов</a></p>
{'<p><a href="/demo" style="display:block;padding:18px;background:#074c49;color:white;border-radius:12px;font-weight:bold">Демо для жюри · от цены до проверки бюджета →</a></p>' if jury else ""}
{jury_example() if jury else ""}
{xlsx_audit.form(not jury)}
<form method="get" action="/"><label>Кабинет Директа · demo работает без доступа<select name="account">{choices}</select></label>
<label>Проект<input name="project" maxlength="60" required value="{esc(project)}"></label>
<button>Открыть проект</button></form>
<p>Открыто: <strong>{esc(account)} / {esc(project)}</strong>. При переключении сначала сохраните изменения. Используйте обезличенные данные. Материалы хранятся локально.</p>
{"" if jury else performance.form(account)}
<p><a href="#studio">Собрать видеокреатив РСЯ из брифа ↓</a></p><form id="campaign" method="post" action="/">
<input type="hidden" name="account" value="{esc(account)}"><input type="hidden" name="project" value="{esc(project)}">

<input type=hidden name=base_revision value="{esc(extra.get('base_revision','new'))}">
<div class="grid">{fields}</div>{textareas}{options}
<label>ID региона Яндекса для Wordstat (сверьте с географией)<input name="region" inputmode="numeric" value="{esc(extra.get('region',''))}"></label>
<label><input type=checkbox name=geo_checked value=yes {"checked" if extra.get("geo_checked")=="yes" else ""}> Сверил ID города вне локального справочника с Директом</label>
{launch_flow.TIMER}{CONTROLS}{controls}<br><button formnovalidate>Проверить бриф</button>
<button>Собрать черновик</button><button formaction="/export">Скачать локальный черновик JSON</button>
{external}</form>
<form method="post" action="/client-workflow" {'hidden' if jury else ''}>
<input type="hidden" name="account" value="{esc(account)}"><input type="hidden" name="project" value="{esc(project)}">
<button>Пошаговый бриф и отчёт собственнику</button></form><p><a href="/rsya-frames" target="_blank" rel="noopener">РСЯ · Подготовить фото в четырёх форматах</a></p>{result}
{VIDEO_STUDIO}
{monthly.FORM}<hr><h2>Проверка одного теста</h2><p>Введите данные за один период. Рекомендации не меняют кабинет.</p>
<form method="post" action="/check"><div class="grid">
<label>Расход, ₽<input type="number" min="0" name="spend" required></label>
<label>Целевой CPA, ₽<input type="number" min="1" name="cpa" required></label>
<label>Целевые лиды<input type="number" min="0" name="leads" required></label></div>
<label><span><input type="checkbox" name="mature"> Срок квалификации прошёл</span></label>
<label>Клики за тот же период (необязательно)<input type="number" min="0" name="clicks"></label>
<label><span><input type="checkbox" name="manual"> Ручное управление ставками</span></label>
<label><span><input type="checkbox" name="verified"> CRM подтверждает уникальные целевые лиды</span></label>
<label><span><input type="checkbox" name="stable"> Данных достаточно, результат повторяется в сопоставимых периодах</span></label>
<label><span><input type="checkbox" name="approved"> Согласован лимит теста 5 CPA</span></label>
<fieldset><legend>Что могло исказить результат? Отметьте все риски</legend>
{"".join(f'<label><input type="checkbox" name="risk_{key}"> {label}</label>' for key,(label,_) in RISKS.items())}</fieldset>
<button>Проверить тест</button></form></main>"""
    return html.encode("utf-8")


class Handler(BaseHTTPRequestHandler):
    jury = False
    services = ()

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "same-origin")
        super().end_headers()

    def reply(self, body: bytes, status=200):
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(body)

    def valid_origin(self, post=False):
        host = self.headers.get("Host")
        public = getattr(self.server, "public_host", "")
        port = self.server.server_port
        allowed = (public,) if public else (f"127.0.0.1:{port}", f"localhost:{port}")
        return host in allowed and (not post or self.headers.get("Origin") ==
                                    ("https://" if public else "http://") + host)

    def do_GET(self):  # noqa: N802
        if not self.valid_origin():
            return self.send_error(403)
        if self.jury and self.path.partition("?")[0] == "/demo":
            import jury_demo
            try:
                return self.reply(jury_demo.page(self.path.partition("?")[2]))
            except ValueError:
                return self.send_error(400)
        if self.path == "/insights":
            return self.reply(insights.page())
        if self.jury and self.path in ("/rsya-frames?sample=0","/rsya-frames?sample=1"):
            import jury_demo
            return self.reply(jury_demo.frame(int(self.path[-1])))
        if self.path == "/rsya-frames":
            return self.reply(rsya_frames.PAGE.encode())
        if self.path.split("?")[0] != "/":
            return self.send_error(404)
        args = parse_qs(self.path.partition("?")[2])
        account = args.get("account", ["demo"])[0]
        project = args.get("project", ["Основной"])[0].strip()
        try:
            store = projects.Project(account, project)
        except ValueError:
            return self.send_error(400)
        fields = store.get("current", "brief") or {}
        fields.update(account=account, project=project, base_revision=store.get("current","revision") or "new")
        self.reply(render(Brief(**{k: fields.get(k, "") for k in FIELDS}), extra=fields, jury=self.jury, services=self.services))

    def do_POST(self):  # noqa: N802
        if self.path == "/client-workflow":
            import client_workflow
            return client_workflow.handle(self)
        if self.path not in ("/", "/empty", "/moderation", "/monthly", "/performance", "/audit", "/audit-ai", "/verify", "/export", "/check", "/suggest", "/demand", "/pagespeed", "/landing"):
            return self.send_error(404)
        if (self.jury or self.path != "/check") and not self.valid_origin(post=True):
            return self.send_error(403)
        try:
            length = int(self.headers.get("Content-Length", 0))
            if self.path in ("/audit", "/audit-ai"):
                if self.jury and self.path == "/audit-ai":
                    return self.send_error(403)
                if not 0 < length <= xlsx_audit.LIMIT + 16384:
                    return self.send_error(413)
                status, result = xlsx_audit.upload(self.headers, self.rfile.read(length), ai=self.path == "/audit-ai")
                return self.reply(result, status)
            if not 0 < length <= 131072:
                return self.send_error(413)
            data = parse_qs(self.rfile.read(length).decode(), max_num_fields=64)
            values = {k: v[0].strip() for k, v in data.items()}
            if any(len(v) > 4000 or len(v.splitlines()) > 100 for v in values.values()):
                return self.send_error(413)
            if self.path in ("/empty","/moderation"):
                if self.jury:
                    return self.send_error(403)
                try:
                    note = moderation.submit(values) if self.path=="/moderation" else direct_review.submit(values)
                except (KeyError, ValueError, RuntimeError, OSError, TypeError, IndexError):
                    return self.reply("Проверьте подтверждение и состояние кабинета перед повтором.".encode(), 409)
                if self.path=="/moderation" and values.get("operation") in ("inspect","launch_check"):
                    return self.reply(('<meta charset="utf-8">'+note).encode())
                return self.reply(('<meta charset="utf-8">'+esc(note)).encode())
            if self.path == "/monthly":
                return self.reply(*monthly.page(values))
            if self.path == "/performance":
                if self.jury:
                    return self.send_error(403)
                try:
                    return self.reply(performance.page(values))
                except (ValueError, KeyError, TypeError, RuntimeError, OSError, ArithmeticError):
                    return self.reply("Отчёт недоступен. Проверьте доступ, привязку счётчика и период.".encode(), 502)
            if self.path == "/check":
                numbers = [int(values[k]) for k in ("spend", "cpa", "leads")]
                if any(abs(n) > 10**12 for n in numbers):
                    raise ValueError
                clicks = int(values["clicks"]) if values.get("clicks") else None
                if clicks is not None and not 0 <= clicks <= 10**12:
                    raise ValueError
                note = diagnose(*numbers, "mature" in values, "approved" in values,
                                stable="stable" in values, verified="verified" in values,
                                manual="manual" in values, clicks=clicks)
                note = risk_note(values, note, *numbers)
                return self.reply(('<meta charset="utf-8"><h2>Рекомендация</h2><p>'
                                   + esc(note) + '</p><p>Изменений в кабинете нет. Вернитесь назад к брифу.</p>').encode())
        except (ValueError, KeyError):
            return self.send_error(400)
        brief = Brief(**{field: values.get(field, "") for field in FIELDS})
        account, project = values.get("account", "demo"), values.get("project", "Основной")
        try:
            store = projects.Project(account, project)
        except ValueError:
            return self.send_error(400)
        if self.path == "/verify":
            try:
                projects.verify(account)
                note = "Чтение кампаний подтверждено. Права на запись не проверялись."
            except (ValueError, RuntimeError, OSError):
                note = "Чтение не подтверждено. Проверьте выбор кабинета и доступ OAuth."
            return self.reply(render(brief, "<section class='result'>" + note + "</section>", values))
        saved = store.get("current","control") or {}
        current_revision = store.get("current","revision") or "new"
        if (values.get("base_revision",current_revision)!=current_revision or
                (values.get("control_version") and values["control_version"]!=saved.get("version"))):
            error="Проект уже изменён. Откройте свежий бриф. Данные не перезаписаны."
            if self.path=="/export":
                self.send_response(409)
                self.send_header("Content-Type","application/json; charset=utf-8")
                self.end_headers()
                return self.wfile.write(json.dumps({"error":error},ensure_ascii=False).encode())
            return self.reply(('<meta charset=utf-8>'+error+' <a href="/">К проектам</a>').encode(),409)
        controls = ""
        store.put("current", "empty_ticket", None)
        audit = audit_brief(brief)
        try:
            offer, findings = review_gate.review(values)
        except ValueError as exc:
            audit["errors"].append(str(exc))
            audit["ready"] = False
        region = values.get("region", "")
        if self.path == "/demand" and not re.fullmatch("[1-9][0-9]{0,9}", region):
            audit["errors"].append("Какой числовой ID региона Яндекса использовать для Wordstat?")
            audit["ready"] = False
        price = values.get("price", "")
        if price and not re.fullmatch(r"[1-9][0-9]{0,8}", price):
            audit["errors"].append("Укажите подтверждённую цену целым числом от 1 до 999999999 ₽.")
            audit["ready"] = False
        previous = store.get("current", "brief")
        if values.get("proof") and previous and previous.get("proof")==values["proof"] and previous.get("benefit")!=values.get("benefit",""):
            audit["errors"].append("Преимущество изменилось. Обновите подтверждение и источник.")
            audit["ready"]=False
        money=r"(?<![0-9])([0-9]{1,3}(?:[ \u00a0\u202f][0-9]{3})+|[0-9]+)(?:[.,]([0-9]{1,2}))?\s*(?:₽|руб|р(?![а-яё])|RUB)"
        prior=(previous or {}).get("price")
        for field in ("benefit","links","callouts","niche","brand","custom","materials","audience"):
            amounts=re.findall(money,offer if field=="benefit" and audit["ready"] else values.get(field,""),re.I)
            if any((price and (str(int("".join(n.split())))!=price or int(frac or 0))) or
                   (not price and prior and "".join(n.split())==prior) for n,frac in amounts):
                audit["errors"].append("В материалах другая или прежняя цена. Сверьте поле «"+field+"».")
                audit["ready"]=False
        pair=[brief.geography.strip().casefold(),region]
        last_pair=store.get("current","geo_pair")
        if last_pair==pair and "geo_checked" not in values and "base_revision" not in values:
            values["geo_checked"]="yes"
        if last_pair and last_pair!=pair:
            values.pop("geo_checked",None)
        if not audit["ready"]:
            current = store.get("current","control")
            if current:
                current["status"]="Повторная проверка"
                store.put("current","control",current)
        if audit["ready"]:
            draft = build(brief, benefit=offer, phrases=values.get("phrases",""), exclusions=values.get("exclusions",""))
            draft["Проверка решений"] = findings
            source = {key: values.get(key, "") for key in (*FIELDS, "phrases", "benefit", "exclusions")}
            source.update({k:values.get(k,"") for k,_ in launch_flow.FIELDS})
            source.update({k:values.get(k,"") for k,_ in review_gate.FIELDS})
            source["price"] = price
            source.update(price_policy.settings(values))
            legacy=source["price_mode"]=="all" and source["price_type"]=="fixed"
            if price and legacy:
                apply_price(draft, price)
            launch_flow.enrich(draft,dict(source,benefit=offer,price=price if legacy else ""))
            if price and not legacy:
                price_policy.apply(draft,source)
            local = {k: values.get(k, "") for k in ("approved_limits", "candidate_limits", "segment_history", "rsya_terms", "rsya_sites", "rsya_interests", "links", "callouts", "share", "hours", "counter", "objective", "cpa", "confirmed")}
            changes = []
            if previous:
                changed = {k for k,v in dict(source, region=region, **local).items() if previous.get(k,"") != v}
                if changed & {"counter","objective","website","goal","lead_definition","niche"}:
                    changes.append("Сверьте счётчик, цель, определение заявки и статистику. Подтверждение цели нужно обновить.")
                    local["confirmed"] = values["confirmed"] = ""
                if changed & {"geography","region","niche","phrases","exclusions","rsya_terms","rsya_sites","rsya_interests"}:
                    changes.append("Сверьте регион, спрос, минус-фразы, аудитории Поиска и РСЯ.")
                if changed & {"brand","materials","custom","audience"}:
                    changes.append("Проверьте фирменный стиль, аудитории и обновлённые задания. Согласуйте макеты повторно.")
                if "price" in changed and (price or previous.get("price")):
                    changes.append("Цена изменилась. Заново согласуйте объявления и изображения. Сверьте цену на сайте, в ссылках и уточнениях.")
                if changed & {"website","benefit","niche","geography","links","callouts"}:
                    changes.append("Проверьте обещания в объявлениях, задания на креативы и посадочную страницу.")
                if changed & {"budget","share","cpa","hours"}:
                    changes.append("Повторно согласуйте распределение бюджета, расписание и стратегию.")
                if changed and not changes:
                    changes.append("Повторно проверьте настройки проекта перед согласованием.")
            draft["Расширения для всех вариантов · на проверку"] = extensions({**source, **local})
            draft["Версия брифа"] = revision(dict(source, region=region, account=account, project=project, **local))
            draft["ID региона Wordstat"] = region or "не задан"
            version = draft["Версия брифа"]
            draft["Кабинет Директа"] = account
            draft["Проект"] = project
            store.put("current","geo_pair",pair if values.get("geo_checked")=="yes" else None)
            store.put("current", "brief", {**source, **local, "region": region,"geo_checked":values.get("geo_checked","")})
            demand_id = revision([account, project, brief.niche, brief.geography, region])
            try:
                if self.path == "/landing":
                    store.put(version, "site", preflight.inspect_site(dict(source,benefit=offer), version))
                elif self.path == "/pagespeed":
                    store.put(version, "psi", pagespeed.check(brief.website, version))
                elif self.path in ("/demand", "/suggest"):
                    key, kind = (demand_id, "demand") if self.path == "/demand" else (version, "model")
                    if self.jury and store.get(key, kind) is not None:
                        draft["Сервис"] = "Использован сохранённый результат. Повторного запроса нет."
                    elif self.jury and not self.server.quota.reserve(self.path):
                        draft["Ошибка сервиса"] = "Лимит запросов исчерпан. Локальный черновик доступен."
                    else:
                        value = demand(brief.niche, region=region) if kind == "demand" else propose({**{k:v for k,v in source.items() if k not in dict(review_gate.FIELDS)}, "benefit":offer})
                        store.put(key, kind, value)
            except (RuntimeError, ValueError, TypeError, KeyError, IndexError, OSError):
                draft["Ошибка сервиса"] = "Запрос не выполнен. Показаны последние сохранённые результаты этой версии."
            site = store.get(version, "site") or {}
            report = store.get(version, "psi") or {}
            draft["PageSpeed перед запуском"] = report or "Нет замеров для этой версии."
            demand_result = store.get(demand_id, "demand")
            if demand_result:
                draft[f"Wordstat • {brief.geography} • ID {region}"] = demand_result
                controls += '<details open><summary>Wordstat · добавьте подходящие фразы</summary>'
                for group in demand_result["Запросы за 30 дней"].values():
                    for term, count in group.items():
                        controls += f'<button type="button" class="term" data-term="{esc(term)}">+ {esc(term)} ({count})</button> '
                controls += "</details>"
                terms = [t for group in demand_result["Запросы за 30 дней"].values() for t in group]
                counts = {t: n for group in demand_result["Запросы за 30 дней"].values() for t, n in group.items()}
                active = set()
                for row in draft["Контроль семантики"]["Разбор"]:
                    row["Wordstat за 30 дней"] = counts.get(row["Фраза"])
                    if row["Статус"] == "В плане":
                        active.add(row["Фраза"])
                draft["Фразы из текущего Wordstat в плане"] = [t for t in terms if t in active]
            model = store.get(version, "model")
            if model:
                draft["Предложения модели для проверки"] = model
                ads = [ad for g in model["Гипотезы модели"] for ad in g["Варианты"]]
                choice_id = revision([version, model])
                if values.get("choice_id") == choice_id:
                    store.put(choice_id, "choice", values.get("choice", ""))
                choice = store.get(choice_id, "choice") or ""
                controls += f'<input type="hidden" name="choice_id" value="{choice_id}"><label>Объявление для экспорта<select name="choice"><option value="">Не выбрано</option>'
                for i, ad in enumerate(ads, 1):
                    selected = "selected" if str(i) == choice else ""
                    controls += f'<option value="{i}" {selected}>{i}. {esc(ad["Заголовок"])} — {esc(ad["Текст"])}</option>'
                    if selected:
                        draft["Выбранное объявление"] = ad
                controls += "</select></label>"
            draft = {"Полнота объявления": coverage(draft, local), **draft}
            preflight.prepare(draft, source, dict(local, region=region), site,
                              report if report.get("Версия") == version else {})
            if price and legacy:
                for task in draft["ТЗ на креативы"]:
                    task["Цена"] = price + " ₽"
            for task in draft["ТЗ на креативы"]:
                task["Преимущество"] = offer
                task["Бренд"] = source["brand"]
                task["Материалы"] = source["materials"]
                task["Условия"] = source["custom"]
                task["Аудитория"] = source["audience"]
            layout = draft["Структура кампаний"] = assemble(draft)
            geo_issue = launch_flow.region_error(brief.geography,region)
            if geo_issue and "вне локального" in geo_issue and values.get("geo_checked")=="yes":
                geo_issue = ""
            if geo_issue:
                layout["Проверить"].append(geo_issue)
            else:
                search_plan.preview(layout, source, region)
            for card in layout["Кампании"]:
                if card["Канал"] == "РСЯ" and not geo_issue:
                    try:
                        card["Пакет РСЯ для проверки"] = network_review(card, source["website"], region)
                    except ValueError as exc:
                        layout["Проверить"].append(str(exc))
            draft["Перед запуском"]["Открытые вопросы"].extend(layout["Проверить"])
            draft["Перед запуском"]["Версия материалов"] = revision([draft["Перед запуском"]["Версия материалов"], layout])
            state, journal = launch_flow.controls(store, draft["Перед запуском"]["Версия материалов"],
                int(re.sub(r"\D","",brief.budget)),values,changes)
            if geo_issue or not region:
                state["status"]="Сверить регион"
            elif not layout["Кампании"] or any(not c.get("Пакет "+c["Канал"].replace("Поиск","Поиска")+" для проверки") for c in layout["Кампании"]):
                state["status"]="Пакет не готов"
            import secrets
            if self.path!="/export" or values.get("control") or changes or not previous or values.get("actual_spend"):
                values["base_revision"]=secrets.token_hex(12)
                store.put("current","revision",values["base_revision"])
            state["split"]=draft["Настройки для согласования"]["Бюджет на неделю, ₽"]
            store.put("current","control",state)
            store.put(state["version"],"reviewed_network",next((c for c in layout["Кампании"] if c["Канал"]=="РСЯ"),None))
            store.put(state["version"],"approved_ads",draft["Варианты объявлений"])
            store.put(state["version"],"approved_ext",draft["Расширения для всех вариантов · на проверку"])
            draft["Контроль передачи"] = state
            draft["Журнал ручной работы"] = journal
            if changes:
                draft["После изменения брифа"] = changes
            if self.path == "/export":
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Disposition", "attachment; filename=campaign.json")
                self.end_headers()
                return self.wfile.write(json.dumps(draft, ensure_ascii=False, indent=2).encode())
            result = launch_flow.panel(state,journal) + preview(draft)
            if not self.jury and not geo_issue and state["status"]=="Согласовано":
                result += direct_review.form(store, draft)
            if not self.jury:
                result += moderation.form(store)
            notice = draft.get("Ошибка сервиса") or draft.get("Сервис")
            if notice:
                result = f'<p role="status">{esc(notice)}</p>' + result
        else:
            if self.path == "/export":
                self.send_response(422)
                self.send_header("Content-Type","application/json; charset=utf-8")
                self.end_headers()
                return self.wfile.write(json.dumps({"error":"Проверьте бриф", "missing":audit["missing"], "errors":audit["errors"]},ensure_ascii=False).encode())
            result = "<section class='result'><h2>Проверьте бриф</h2>" + "<br>".join(esc(q) for q in [QUESTIONS[k] for k in FIELDS if not getattr(brief, k).strip()] + audit["errors"]) + "</section>"
        self.reply(render(brief, result, values, controls, jury=self.jury, services=self.services))

    def log_message(self, *_args):
        pass


if __name__ == "__main__":
    print("AI-директолог MVP: http://127.0.0.1:8000")
    HTTPServer(("127.0.0.1", 8000), Handler).serve_forever()
