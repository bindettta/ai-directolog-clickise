#!/usr/bin/env python3
"""Dependency-free first MVP: brief -> readiness audit -> draft plan."""
from dataclasses import asdict, dataclass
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
    "budget": "Рекламный бюджет", "lead_definition": "Определение лида",
}


def audit_brief(brief: Brief) -> dict:
    missing = [label for field, label in FIELDS.items() if not getattr(brief, field).strip()]
    return {"ready": not missing, "missing": missing}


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


def render(brief: Brief, result: str = "") -> bytes:
    fields = "".join(
        f'<label>{label}<input name="{field}" value="{esc(getattr(brief, field))}" required></label>'
        for field, label in FIELDS.items() if field not in {"goal", "lead_definition"}
    )
    textareas = "".join(
        f'<label>{FIELDS[field]}<textarea name="{field}" required>{esc(getattr(brief, field))}</textarea></label>'
        for field in ("goal", "lead_definition")
    )
    html = f"""<!doctype html><html lang="ru"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>AI-директолог</title>
<style>body{{font:16px system-ui;max-width:820px;margin:40px auto;padding:0 20px;background:#f7f7f5}}main{{background:#fff;padding:28px;border:1px solid #ddd;border-radius:14px}}h1{{margin-top:0}}.grid{{display:grid;grid-template-columns:1fr 1fr;gap:14px}}label{{display:flex;flex-direction:column;gap:6px;margin-top:14px;font-weight:600}}input,textarea{{font:inherit;padding:10px;border:1px solid #bbb;border-radius:8px}}textarea{{min-height:70px}}button{{margin-top:18px;padding:11px 18px;background:#1f6feb;color:#fff;border:0;border-radius:8px;font-weight:700}}.result{{margin-top:24px;padding:18px;background:#eef4ff;border-radius:10px}}@media(max-width:650px){{.grid{{display:block}}}}</style>
<main><h1>AI-директолог</h1><p>Первый срез: бриф → проверка готовности → черновой план.</p>
<form method="post"><div class="grid">{fields}</div>{textareas}<button>Проверить бриф</button></form>{result}</main>"""
    return html.encode("utf-8")


class Handler(BaseHTTPRequestHandler):
    def reply(self, body: bytes):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        self.reply(render(Brief()))

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length", 0))
        data = parse_qs(self.rfile.read(length).decode(), keep_blank_values=True)
        brief = Brief(**{field: data.get(field, [""])[0] for field in FIELDS})
        audit = audit_brief(brief)
        if audit["ready"]:
            plan = campaign_plan(brief)
            steps = "".join(f"<li>{esc(step)}</li>" for step in plan["steps"])
            result = f"<section class='result'><h2>Бриф готов</h2><ol>{steps}</ol><p>{esc(plan['safety_note'])}</p></section>"
        else:
            result = f"<section class='result'><h2>Нужны уточнения</h2><p>Не хватает: {', '.join(map(esc, audit['missing']))}</p></section>"
        self.reply(render(brief, result))

    def log_message(self, *_args):
        pass


if __name__ == "__main__":
    print("AI-директолог MVP: http://127.0.0.1:8000")
    HTTPServer(("127.0.0.1", 8000), Handler).serve_forever()
