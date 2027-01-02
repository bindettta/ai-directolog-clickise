"""Build a three-niche trial report from confirmed campaign results."""
import json
from decimal import Decimal
from pathlib import Path
from service_costs import totals

def summary(rows):
    if len(rows)!=3 or len({r['niche'].strip().casefold() for r in rows})!=3:
        raise ValueError('Нужны три разные ниши')
    results=[]
    for r in rows:
        spend=Decimal(str(r['spend']))
        n,q=r['results'],r['qualified']
        log=r['journal']
        if (not r['niche'].strip() or not r['version'] or not spend.is_finite() or spend<0 or
            type(q)!=int or type(n)!=int or not 0<=q<=n or log['manual']<0):
            raise ValueError
        results.append(dict(niche=r['niche'],version=r['version'],spend=str(spend),results=n,
            qualified=q,quality_pct=round(100*q/n,2) if n else None,
            cost_per_result=str(round(spend/n,2)) if n else None,
            confirmed=bool(n and r.get('organizer_confirmed') is True),
            manual_minutes=round(log['manual']/60,2),moderation_seconds=log.get('moderation_seconds'),
            history=log['events'],conclusions=r['conclusions']))
    return results

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('trials',type=Path)
    parser.add_argument('ledger',type=Path)
    args=parser.parse_args()
    print(json.dumps(dict(trials=summary(json.loads(args.trials.read_text())),models=totals(args.ledger)),
                     ensure_ascii=False,indent=2))
