"""Optional per-run service ledger. Never stores prompts or credentials."""
import os
from contextlib import closing
from decimal import Decimal
from pathlib import Path
import sqlite3

def begin(model):
    raw=os.getenv('CLICKISE_COST_DB')
    if not raw:
        return None
    path=Path(raw)
    if not path.is_absolute() or path.is_symlink() or path.parent.stat().st_mode & 0o077:
        raise ValueError('Нужен закрытый каталог учёта')
    with closing(sqlite3.connect(path)) as db,db:
        db.execute('CREATE TABLE IF NOT EXISTS expenses(id INTEGER PRIMARY KEY,stamp TEXT DEFAULT CURRENT_TIMESTAMP,model TEXT,rubles TEXT)')
        key=db.execute('INSERT INTO expenses(model) VALUES(?)',(str(model)[:80],)).lastrowid
    return path,key

def finish(ticket,response):
    if not ticket or not isinstance(response,dict):
        return
    try:
        price=Decimal(str(response['usage']['cost_rub']))
        if not price.is_finite() or price<0:
            return
    except (ArithmeticError,KeyError,TypeError):
        return
    path,key=ticket
    with closing(sqlite3.connect(path)) as db,db:
        db.execute('UPDATE expenses SET rubles=? WHERE id=? AND rubles IS NULL',(str(price),key))

def totals(path):
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro',uri=True)) as db:
        rows=db.execute('SELECT model,rubles FROM expenses ORDER BY id').fetchall()
    return dict(calls=len(rows),unconfirmed=sum(price is None for _,price in rows),
                rubles=str(sum((Decimal(price) for _,price in rows if price is not None),Decimal(0))))
