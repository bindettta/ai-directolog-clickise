"""Read the latest revision of each labelled Search cohort."""
from contextlib import closing
import json
import sqlite3
from ab_csv import ImportIssue


def reports(root, ref=None):
    path=root/'sales.sqlite3'
    if not path.exists():
        return []
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True)) as db:
        tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {'reports','directions','project_niche'}<=tables:
            return []
        sql="""WITH latest AS (
             SELECT max(rowid) AS id FROM reports GROUP BY project,campaign,start,end
          )
          SELECT r.rowid,r.project,r.campaign,r.start,r.end,n.niche,r.payload
          FROM latest l JOIN reports r ON r.rowid=l.id
          JOIN directions d ON d.project=r.project AND d.campaign=r.campaign
          LEFT JOIN project_niche n ON n.project=r.project
          WHERE d.channel='Поиск' """
        items=[]
        for i,project,campaign,start,end,niche,payload in db.execute(
                sql+('AND l.id=? ' if ref is not None else '')+'ORDER BY r.end DESC,r.rowid DESC LIMIT 100',
                (ref,) if ref is not None else ()):
            v,closed=json.loads(payload)
            metrics=dict(cost=v['spent'],leads=v['leads'],handled=v['handled'],good=v['quality'],paid=v['paid'])
            if 'clicks' in v:
                metrics['clicks']=v['clicks']
            net=v['margin']+v['extra']-v['refund']-v['spent']
            items.append(dict(id=i,project=project,campaign=campaign,start=start,end=end,niche=niche or '',
                              mature=closed,metrics=metrics,net=net,refund=v['refund'],extra=v['extra']))
        return items


def from_report(root, data, rows):
    from ab_hypotheses import generate
    ref=data['report']
    if type(ref) is not int or not 0<ref<2**63:
        raise ImportIssue('Выберите отчёт заново.')
    items=reports(root,ref)
    if not items:
        raise ImportIssue('Версия отчёта изменилась. Обновите страницу и выберите актуальную.')
    r=items[0]
    if data.get('project')!=r['project'] or (r['niche'] and data.get('niche')!=r['niche']):
        raise ImportIssue('Проект или ниша изменились. Выберите отчёт заново.')
    plan=generate(dict(data,**r['metrics'],mature=r['mature']),rows)
    note=f"Остаток после рекламы и возвратов {r['net']} ₽. Потери от возвратов {r['refund']} ₽."
    if r['net']<=0:
        note+=' До нового расхода проверьте маржу и причины потерь.'
    elif r['net']<=r['extra']:
        note+=' Положительный итог зависит от повторных продаж.'
    plan['why']=note+' '+plan['why']
    plan['source']={k:r[k] for k in ('id','campaign','project','start','end')}
    return plan
