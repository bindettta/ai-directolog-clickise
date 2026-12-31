"""Owner-only import. No external requests or permanent review storage."""
import importlib.util
import json
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile, BadZipFile
from datetime import date

ROOT = Path(__file__).resolve().parent


def module(name, skill):
    path = ROOT / 'skills' / skill / 'scripts' / (name + '.py')
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


sources = module('review_sources', 'review-batch-ru')
offers = module('offers', 'review-report-ru')


def read_file(blob, ext, label, sheet='', column=''):
    if ext not in ('xlsx','csv','tsv','json','txt') or not 0 < len(blob) <= 8*1024**2:
        raise ValueError
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / ('data.' + ext)
        path.write_bytes(blob)
        if ext == 'xlsx':
            with ZipFile(path) as book:
                if len(book.infolist()) > 500 or sum(x.file_size for x in book.infolist()) > 32000000:
                    raise ValueError
            for folder in (ROOT/'.venv/lib').glob('python*/site-packages'):
                if str(folder) not in sys.path:
                    sys.path.append(str(folder))
        if ext == 'json':
            obj = json.loads(blob.decode('utf-8-sig'))
            orgs = (obj['organizations'] if isinstance(obj,dict) and obj.get('schema')=='reviews-batch/1'
                    else [obj if isinstance(obj,dict) else {'reviews':obj}])
        else:
            groups = {}
            for row in sources.load(str(path),sheet_name=sheet,column=column):
                company, branch = row.get('company'), row.get('branch')
                key = (company or branch or label, branch if company else None)
                groups.setdefault(key, []).append(row)
            orgs = [{'name':name,'branch':branch,'reviews':v} for (name,branch),v in groups.items()]
    return normalize(orgs,label)


def normalize(orgs,label):
    if not isinstance(orgs,list) or not 1 <= len(orgs) <= 20:
        raise ValueError
    rows, notes, names = [], [], set()
    for org in orgs:
        name = str(org.get('name') or label).strip()
        branch = org.get('address') or org.get('branch')
        if branch:
            name += ' · ' + str(branch)
        if name in names or not name or not isinstance(org['reviews'],list):
            raise ValueError
        names.add(name)
        seen, days = set(), []
        missing = duplicates = short = unrated = used = 0
        for row in org['reviews']:
            if isinstance(row,str):
                row = {'text':row}
            text = (row.get('text') or '').strip()
            if not text:
                missing += 1
                continue
            rid = row.get('id')
            if rid is not None and str(rid).strip():
                if str(rid) in seen:
                    duplicates += 1
                    continue
                seen.add(str(rid))
            score = str(row.get('stars'))
            if score not in ('1','2','3','4','5'):
                score = ''
                unrated += 1
            try:
                day = date.fromisoformat(str(row.get('date'))[:10]).isoformat()
                days.append(day)
            except ValueError:
                day = ''
            short += bool(row.get('possibly_truncated') or text.endswith(('…','...')))
            rows.append([name,score,text,day])
            used += 1
            if len(rows)>20000 or len(text)>20000 or len(name)>300:
                raise ValueError
        period = f"{min(days)} — {max(days)}" if days else "нет распознанных дат"
        note = (f"{name} · {period} · без даты {used-len(days)} · без оценки {unrated} · "
                f"без текста {missing} · повторных ID {duplicates} · возможно обрезано {short}")
        if org.get('status')=='partial' or org.get('count',len(org['reviews']))!=len(org['reviews']):
            note += ' · неполная выгрузка'
        if org.get('excluded_unknown_dates'):
            note += f" · исключено без даты при сборе {org['excluded_unknown_dates']}"
        notes.append(note)
    return dict(rows=rows, notes=notes)


def upload(handler,size):
    from urllib.parse import unquote
    if not 0 < size <= 8*1024**2:
        return handler.reply(b'{}',413)
    def field(name):
        return unquote(handler.headers.get('X-Review-'+name,'')).strip()
    try:
        result = read_file(handler.rfile.read(size),field('Type'),field('Company'),field('Sheet'),field('Column'))
        if not result['rows']:
            result['error']='Нет текстов отзывов. Проверьте столбец или пропустите этот этап.'
    except SystemExit as exc:
        result = {'error':str(exc)[:500]}
    except Exception:
        result = {'error':'Проверьте формат, организацию и объём файла. До 20 компаний и 20 000 отзывов.'}
    return handler.reply(json.dumps(result).replace('<',r'\u003c').encode(),422 if 'error' in result else 200)
