"""Project interview and staff-only report preview."""
import importlib.util
from decimal import DecimalException
from html import escape
from pathlib import Path
from urllib.parse import parse_qs, urlencode
import projects


def load(skill, name):
    path = Path(__file__).parent / "skills" / skill / "scripts" / (name + ".py")
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


brief = load("brief-interview-ru", "interview")
report = load("owner-report-ru", "render")


def handle(h):
    if h.jury or not h.valid_origin(post=True):
        return h.send_error(403)
    try:
        size = int(h.headers.get("Content-Length", 0))
        if not 0 < size <= 65536:
            return h.send_error(413)
        fields = parse_qs(h.rfile.read(size).decode(), max_num_fields=24)
        values = {k: v[0].strip() for k, v in fields.items()}
        return h.reply(page(values).encode())
    except (ValueError, KeyError, DecimalException):
        return h.reply("Проверьте поля и числа. Вернитесь назад для исправления.".encode(), 400)


def page(v):
    project = v["project"]
    store = projects.Project(v["account"], project)
    state = store.get("current", "interview") or dict(answers={}, include=[], omit=[])
    if "competitors" not in state["include"] and "competitors" not in state["omit"]:
        state["include"].append("competitors")
    action = v.get("action")
    if action == "report":
        kind = v["kind"]
        if kind not in ("week", "month"):
            raise ValueError
        metrics = {label: int(v[key]) if v.get(key) else None
                   for key, label in (("leads", "Заявки"), ("qualified", "Квалифицированные"), ("sales", "Продажи"))}
        data = dict(period=v["period"], spend=v["spend"], budget=v.get("budget"),
                    metrics=metrics, paragraphs=[v.get("notes", "")], url=v.get("url", ""))
        return report.build({"project": project, kind: data})[0]
    if action:
        if action in ("answer", "skip", "later") and v["id"] != brief.next_step(state).get("id"):
            raise ValueError
        event = dict(action=action, text=v.get("text", ""))
        if action == "edit":
            event.update(id=v["field"], include=[v["field"]])
        brief.transition(state, event)
        store.put("current", "interview", state)
    step = brief.next_step(state)
    hidden = "".join(f'<input type=hidden name="{k}" value="{escape(v[k])}">' for k in ("account", "project"))
    home = escape(urlencode({k: v[k] for k in ("account", "project")}))
    question = "Опрос завершён"
    if step["status"] == "ask":
        question = f"""<input type=hidden name=id value="{step['id']}">
        <label>{escape(step['question'])}<textarea name=text maxlength=4000></textarea></label>
        <button name=action value=answer>Ответить</button>
        <button name=action value=later>Вернуться позже</button>
        <button name=action value=skip>Пропустить</button>"""
    options = "".join(f'<option value="{q["id"]}">{escape(q["label"])}</option>' for q in brief.Q)
    return f"""<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width, initial-scale=1">
    <title>Бриф и отчёт</title><style>body{{max-width:740px;margin:auto;padding:20px;font:17px/1.5 system-ui;color:#162946}}
    input,button,select,textarea{{padding:9px;margin:5px 0;font:inherit;max-width:100%;box-sizing:border-box}}
    label,input,textarea{{display:block}}textarea{{width:100%;height:100px}}pre{{white-space:pre-wrap;overflow-wrap:anywhere;background:#eef5ff;padding:16px}}</style>
    <a href="/?{home}">К проекту</a><h1>{escape(project)} · Бриф</h1>
    <form method=post>{hidden}{question}
    <p><select name=field>{options}</select> <button name=action value=edit>Задать вопрос</button></p>
    <button name=action value=return>К отложенным</button>
    <button name=action value=finish>Завершить</button></form>
    <pre>{escape(brief.render(state))}</pre>
    <h2>Отчёт собственнику</h2><p>Введите показатели за период. Пустое поле означает отсутствие данных.</p>
    <form method=post target=_blank rel=noopener>{hidden}
    <select name=kind><option value=week>Неделя</option><option value=month>Месяц</option></select>
    <label>Даты<input name=period required></label>
    <label>Расход, ₽<input type=number min=0 step=0.01 name=spend required></label>
    <label>Бюджет, ₽<input type=number min=0 step=0.01 name=budget></label>
    <label>Заявки<input type=number min=0 name=leads></label>
    <label>Квалифицированные<input type=number min=0 name=qualified></label>
    <label>Продажи<input type=number min=0 name=sales></label>
    <label>Динамика, тесты и планы<textarea name=notes></textarea></label>
    <label>Ссылка на статистику HTTPS<input type=url name=url></label>
    <button name=action value=report>Открыть черновик без отправки</button></form>"""
