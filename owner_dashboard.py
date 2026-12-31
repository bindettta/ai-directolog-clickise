"""Private, read-only Direct dashboard."""
from datetime import datetime, timedelta
from html import escape
from zoneinfo import ZoneInfo
import audit_model
import performance
from integrations.config import secret

STATES = dict(OFF='Выключена', ON='Включена', ARCHIVED='В архиве',
              SUSPENDED='Приостановлена', ENDED='Завершена')
STYLE = """
*{box-sizing:border-box}body{margin:0 auto;padding:4vw;max-width:1280px;background:#f6f5f0;color:#242222;font:16px/1.5 system-ui}
header,nav,section{display:flex;flex-wrap:wrap;gap:12px;align-items:center}header{justify-content:space-between}
h1{font-size:clamp(24px,4vw,36px);margin:16px 0}small{display:block;color:#625d56}
article,aside,main{background:white;border-radius:16px;padding:18px;margin:12px 0}
article{flex:1 1 140px;margin:0}b{display:block;font-size:23px}section{margin-top:22px}
aside{border-left:5px solid #eeb14b}main{overflow:auto}table{border-collapse:collapse;width:100%}
th,td{text-align:right;padding:13px 10px;border-bottom:1px solid #eee;white-space:nowrap}
td:first-child,th:first-child{text-align:left;white-space:normal;min-width:215px;overflow-wrap:anywhere}
a,button{background:#fff;color:inherit;text-decoration:none;padding:9px 14px;border:0;border-radius:20px;font:inherit;cursor:pointer}
a[aria-current],button{background:#39244b;color:white}pre{white-space:pre-wrap;font:inherit}
"""
PROMPT = """Разбери статистику нескольких кампаний Директа за полные дни.
Для двух приоритетных проверок укажи номер строки, наблюдение с цифрами и действие.
Канал, валюта и цели неизвестны. Не придумывай заявки, нормативы или окупаемость.
Если есть отметка журнала, учти её как прошлое наблюдение, не доказательство причины. При риске отката сначала запроси проверку результата. Не советуй отключение и изменение бюджета. На русском до 130 слов."""


def metrics(values):
    if values is None:
        return ['—'] * 5
    views, clicks, cost = values
    return [views, clicks, f'{100*clicks/views:.2f}%' if views else '—',
            f'{cost:.2f}', f'{cost/clicks:.2f}' if clicks else '—']


def analysis(data, days, requested):
    if not all(secret(k, required=False) for k in ('DRAFT_CHAT_URL','DRAFT_CHAT_KEY','DRAFT_CHAT_MODEL')):
        return 'ИИ пока не подключён к кабинету.'
    if not requested:
        return ('<form method="post"><button>Получить рекомендации ИИ</button></form>'
                '<small>Модели передаются период, номера строк, показы, клики и расходы и статус последней проверки из журнала без текстов, названий и ID.</small>')
    try:
        answer = audit_model.complete(PROMPT, dict(дней=days, кампании=data))
        return '<pre>' + escape(answer) + '</pre>'
    except Exception:
        return 'ИИ временно недоступен. Статистика сохранена на экране.'


def render(login, token, rows, days, requested=False):
    end = datetime.now(ZoneInfo('Europe/Moscow')).date() - timedelta(days=1)
    start = end - timedelta(days=days-1)
    links = ''.join(f'<a href="?days={n}"' + (' aria-current="page"' if days == n else '') +
                    f'>{n} дн.</a>' for n in (7,14,30,90))
    html = f"""<!doctype html><html lang="ru"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Директ · Кампании</title><style>{STYLE}</style>
    <header><strong>AI-директолог / {escape(login)}</strong>Только чтение</header>
    <nav><a href="/owner/business">Яндекс Бизнес</a> · <a href="/owner/center">Центр управления</a> · <a href="/owner/market">Конкуренты</a> · <a href="/owner/week">План недели</a> · <a href="/owner/history">Журнал решений</a> · <a href="/owner/insights#report">Отчёт собственнику</a> · <a href="/owner/insights#reviews">Отзывы и объявления</a></nav>
    <h1>Кампании · {len(rows)}</h1><nav>{links} {start:%d.%m.%Y} — {end:%d.%m.%Y} МСК</nav>"""
    try:
        stats = performance.campaign_stats(login, str(start), str(end), token)
        message = ('Отчёт формируется. Обновите страницу через минуту.' if stats is None
                   else 'За период нет статистики. Попробуйте выбрать другой период.')
    except Exception:
        stats = {}
        message = 'Не удалось получить статистику Директа. Повторите запрос позже.'
    stats = stats or {}
    campaigns = {int(r['Id']):r for r in rows}
    for cid in stats:
        campaigns.setdefault(cid, dict(Name='В отчёте без названия', State='—'))
    labels = ['Показы','Клики','CTR','Расход','Цена клика']
    if stats:
        totals = tuple(map(sum,zip(*stats.values())))
        html += '<section>' + ''.join(f'<article>{k}<b>{v}</b></article>'
                  for k,v in zip(labels,metrics(totals))) + '</section>'
        message = 'Расход с НДС в валюте кабинета. Без данных о целях нельзя оценить стоимость заявки.'
        if totals[2]:
            top = max(stats,key=lambda k:stats[k][2])
            message += (f' На «{escape(campaigns[top]["Name"])}» приходится '
                        f'{100*stats[top][2]/totals[2]:.1f}% расхода. Начните проверку с заявок по этой кампании.')
    html += f'<aside>{message}</aside>'
    from owner_history import signals
    history = signals(login)
    html += account_audit(campaigns,stats,history)
    body, data = [], []
    for number,cid in enumerate(sorted(campaigns,key=lambda k:stats.get(k,(0,0,-1))[2],reverse=True),1):
        row = campaigns[cid]
        state = escape(STATES.get(row['State'],row['State']))
        cells = ''.join(f'<td>{x}</td>' for x in metrics(stats.get(cid)))
        body.append(f'<tr><td>{number}. {escape(row["Name"])}<small>{cid} · {state}</small></td>{cells}</tr>')
        if cid in stats:
            views, clicks, cost = stats[cid]
            data.append(dict(строка=number, показы=views, клики=clicks, расход=str(cost)))
            if cid in history:
                data[-1]['журнал'] = history[cid]
                html += f'<small>Строка {number} · журнал Директа · {escape(history[cid])}</small>'
    if data:
        html += analysis(data[:30],days,requested)
        if len(data)>30:
            html += '<small>Для ИИ выбраны первые 30 кампаний по расходу.</small>'
    heads = ''.join(f'<th>{x}</th>' for x in ['Кампания · статус сейчас']+labels)
    return (html + f'<main><table><tr>{heads}</tr>{"".join(body)}</table></main>'
            '<small>Прочерк означает отсутствие данных или невозможность расчёта.</small></html>').encode()


def account_audit(campaigns,stats,history):
    checks=[]
    for cid,row in campaigns.items():
        name=escape(row['Name'])
        if cid in history:
            checks.append((0,0,f'{name} · проверить запись журнала — {escape(history[cid])}.'))
        if not stats:
            continue
        if cid not in stats:
            if row['State']=='ON':
                checks.append((3,0,f'{name} · сейчас включена, за период нет строки. Сверить даты запуска и расписание.'))
            continue
        views,clicks,cost=stats[cid]
        if clicks>views or (cost and not clicks):
            checks.append((1,-cost,f'{name} · расход {cost:.2f}, показы {views}, клики {clicks}. Сверить выгрузку и модель оплаты.'))
        elif views and not clicks:
            checks.append((2,0,f'{name} · {views} показов без кликов. Проверить релевантность и площадки.'))
        elif not views and row['State']=='ON':
            checks.append((3,0,f'{name} · нет показов. Проверить сроки и ограничения.'))
    if not stats:
        checks.append((0,0,'Статистика недоступна или пуста. Не считать расход нулевым.'))
    if not checks:
        checks.append((4,0,'Явных расхождений в трафике нет. Сверить цену и качество заявок с CRM.'))
    return ('<main><h2>Аудит кабинета</h2><p>Проверки по трафику и журналу решений. '
            'Текущий статус кампании мог отличаться в выбранном периоде.</p><ol>'
            + ''.join(f'<li>{text}</li>' for _,_,text in sorted(checks))
            + '</ol><a href="/owner/client">Проверить экономику кампании</a></main>')
