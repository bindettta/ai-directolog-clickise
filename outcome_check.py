"""Read-only evidence for a specific campaign and a completed follow-up window."""
from datetime import date,timedelta
import json
import math
from pathlib import Path
import campaign_join

def compare(db,cid,data,today,root,folder):
    day=int(data['day'])
    row=db.execute('''SELECT c.login,c.campaign,r.started FROM recommendations r
                      JOIN clients c ON c.id=r.client WHERE r.id=? AND c.id=?''',(data['rec'],cid)).fetchone()
    if not row or not row[2] or day not in (3,7,14):
        raise ValueError
    login,campaign,start=row
    if (folder/'aidirectolog-login').read_text().strip()!=login:
        raise ValueError
    cfg=json.loads((root/'morning-counters.json').read_text())[login]
    if not isinstance(cfg,dict) or not cfg.get('goal'):
        raise ValueError
    start=date.fromisoformat(start)
    delta=timedelta(days=day)
    one=timedelta(days=1)
    if start+delta>=today:
        return 'Дождитесь закрытия периода. День внедрения исключён.'
    periods=[(start-delta,start-one),(start+one,start+delta)]
    reports=campaign_join.read(cfg,folder,periods)
    if not isinstance(reports,list) or len(reports)!=2:
        raise ValueError
    lines=[]
    values=[]
    for report,(a,b) in zip(reports,periods):
        if report['sampled']:
            raise ValueError
        item,=[r for r in report['rows'] if r[0]==int(campaign)]
        cost,clicks,visits,hits=item[1:5]
        if not all(type(x) in (float,int) and math.isfinite(x) and x>=0 for x in (cost,clicks,visits,hits)):
            raise ValueError
        values.append((cost,hits))
        unit=f'{cost/hits:.2f}' if hits else 'нет оценки'
        lines.append(f'{a} — {b} · расход {cost:.2f}, клики {clicks}, визиты {visits}, достижения {hits}, цена цели {unit}.')
    (old,n),(new,m)=values
    if not m or not n:
        lines.append('Сравнение цены невозможно. Сверьте цель и отложенные обращения.')
    elif new*n>old*m:
        lines.append('Цена цели выросла. Сверьте качество заявок и задержку. Если ухудшение устойчиво, рассмотрите откат.')
    elif new*n<old*m:
        lines.append('Цена цели снизилась. Проверьте объём и качество заявок.')
    else:
        lines.append('Цена цели не изменилась.')
    lines.append('Достижения цели не равны уникальным заявкам. Сравнение не доказывает эффект изменения.')
    return '\n'.join(lines)
