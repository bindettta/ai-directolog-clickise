"""Read the static example as JSON without executing supplied HTML."""
import json
from pathlib import Path

ROOT = Path(__file__).parent


def page(owner=False):
    source = (ROOT / 'docs/evaluation/mendeleev-reviews.html').read_text()
    data, _ = json.JSONDecoder().raw_decode(source.split('const cfg=', 1)[1])
    payload = json.dumps(data, ensure_ascii=False).replace('<', r'\u003c')
    page = (ROOT / 'insights.html').read_text()
    from telegram_guide import html
    page = page.replace('<h2>Отчёт собственнику</h2>', '<h2>Отчёт собственнику</h2>'+html())
    if owner:
        page = page.replace('<div id="telegram">', '<div id="telegram"><a href="/owner/telegram">Подключить Telegram пошагово</a>')
        page = page.replace('<a href="/">← AI-директолог', '<a href="/owner/">← Кабинет').replace(
            'Данные обрабатываются в этой вкладке.', 'Внешние запросы выполняются только по кнопкам с подтверждением.')
        tools = (ROOT / 'owner_tools.html').read_text().replace('JOIN_ENABLED', 'yes').replace('PLAN_ENABLED', 'yes')
        template = (ROOT / 'skills/review-report-ru/assets/template.html').read_text()
        tools = tools.replace('__REVIEW_TEMPLATE__', json.dumps(template, ensure_ascii=False).replace('<', r'\u003c'))
        page = page.replace('</html>', tools + '</html>')
        page = page.replace('</html>', (ROOT / 'planning.html').read_text() + '</html>')
    return page.replace('__DATA__', payload).encode()
