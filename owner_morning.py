"""Private morning briefing. Preview only."""

from datetime import datetime

from pathlib import Path
from zoneinfo import ZoneInfo

from owner_center import page


def brief(root,today):
    cards,counts,urgent,warnings,opened,late=page(root,today,digest=True)
    lines=[f'☀️ Clickise · {today:%d.%m.%Y} · МСК',
           'По сохранённым отчётам. Без обновления Директа.',
           f'Проектов {len(cards)} · открытых задач {opened} · просрочено {late}']
    for warning in dict.fromkeys(warnings):
        lines.append('⚠️ '+warning)
    sales=[f'{name} · {title} · {note}' for name in sorted(cards) for link,title,note in cards[name] if link=='sales']
    if sales:
        lines.extend([f'Заявок без обработки {counts["pending"]} · кампаний в минусе {counts["loss"]} · со снижением {counts["down"]}',
                      'Остаток после рекламы и возвратов, до постоянных расходов.'])
    else:
        lines.append('Нет отчётов о продажах. Добавьте расходы, заявки и оплаты.')
    lines.extend([f'К проверке A/B — {counts["due"]}', '', 'План на сегодня'])
    if not urgent:
        lines.append('Срочных задач в доступных журналах нет. Сверьте полноту данных.')
    def add(items,budget):
        used=0
        for i,item in enumerate(items,1):
            text=' '.join(item.split())
            text=f'{i}. '+(text if len(text)<=350 else text[:347]+'…')
            used+=len(text.encode('utf-16-le'))//2+1
            if used>budget:
                lines.append(f'Ещё {len(items)-i+1} в центре управления.')
                break
            lines.append(text)
    add([text for _,text in urgent],1850 if sales else 2700)
    if sales:
        lines.extend(['','Финансы по кампаниям'])
        add(sales,940)
    lines.append('\nhttps://aidirectolog.pro/owner/center')
    return '\n'.join(lines)


def preview(root=None,today=None):
    from html import escape
    text=brief(root or Path.home()/'.local/share/aidirectolog',today or datetime.now(ZoneInfo('Europe/Moscow')).date())
    return ("""<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Утренняя сводка Clickise</title><style>body{max-width:680px;margin:auto;padding:20px;font:16px/1.5 system-ui;background:#eff4f7;color:#152943}pre{white-space:pre-wrap;overflow-wrap:anywhere;font:inherit;background:white;padding:20px;border-radius:16px}a{color:#006556}</style>
<a href="/owner/center">← Центр управления</a><h1>Утренняя сводка</h1><p>Предпросмотр по текущим данным. Сообщение не отправляется.</p><pre>"""+escape(text)+'</pre></html>').encode()


