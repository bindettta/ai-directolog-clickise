"""Local tables and link-readable Google Sheets. Optional read-only Google Sheets token."""
import csv, io, json, re, sys, os
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from urllib.request import build_opener, HTTPRedirectHandler
from urllib.error import URLError

def fail(msg):
    raise SystemExit(msg)

class GoogleOnly(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        u=urlsplit(newurl)
        if u.scheme!='https' or not (u.hostname=='docs.google.com' or (u.hostname or '').endswith('.googleusercontent.com')):
            fail('Нет доступа к таблице. Используйте подключённый аккаунт или XLSX/CSV.')
        return super().redirect_request(req,fp,code,msg,headers,newurl)

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args):fail('Неожиданный редирект Google API.')

def private_sheet(doc,gid,token):
    from urllib.parse import quote
    from urllib.request import Request
    base='https://sheets.googleapis.com/v4/spreadsheets/'+doc
    def fetch(suffix):
        req=Request(base+suffix,headers={'Authorization':'Bearer '+token})
        try:
            with build_opener(NoRedirect()).open(req,timeout=25) as r:
                body=r.read(16000001)
                if len(body)>16000000:fail('Разделите лист на части до 16 МБ.')
                return json.loads(body)
        except (URLError,TimeoutError,OSError,ValueError):
            fail('Ошибка Google Sheets API. Проверьте права, срок действия токена и доступность листа.')
    sheets=fetch('?fields=sheets(properties(sheetId,title))')['sheets']
    selected=next((x['properties'] for x in sheets if gid is None or str(x['properties']['sheetId'])==gid),None)
    if not selected:fail('Вкладка с указанным gid не найдена.')
    ref="'"+selected['title'].replace("'","''")+"'"
    return fetch('/values/'+quote(ref,safe='')+'?majorDimension=ROWS').get('values',[])

def google(url):
    u=urlsplit(url)
    m=re.fullmatch(r'/spreadsheets/(?:u/\d+/)?d/([A-Za-z0-9_-]+)(?:/.*)?',u.path)
    if u.scheme!='https' or u.netloc!='docs.google.com' or not m or m[1]=='e':
        fail('Нужна обычная ссылка Google Таблиц на нужную вкладку.')
    gid=parse_qs(u.fragment).get('gid',parse_qs(u.query).get('gid',[None]))[0]
    if gid is not None and not re.fullmatch('[0-9]+',gid):fail('Неверный gid')
    token=os.getenv('REVIEW_SHEETS_TOKEN')
    if token:return private_sheet(m[1],gid,token)
    target='https://docs.google.com/spreadsheets/d/'+m[1]+'/export?format=csv'
    if gid is not None:target+='&gid='+gid
    try:
        with build_opener(GoogleOnly()).open(target,timeout=25) as r:
            raw=r.read(16000001)
            if r.headers.get_content_type()=='text/html' or raw.lstrip().startswith(b'<'):
                fail('Не получен CSV. Проверьте доступ или загрузите XLSX/CSV.')
            if len(raw)>16000000:fail('Разделите таблицу на части до 16 МБ.')
            return raw.decode('utf-8-sig')
    except (URLError,TimeoutError,UnicodeError,OSError):
        fail('Не удалось получить лист. Проверьте ссылку и доступ или загрузите XLSX/CSV.')

def review_record(row, header, index):
    from datetime import date, datetime
    def cell(i):
        return row[i] if i<len(row) and row[i] is not None else ''
    result={'text':str(cell(index)).strip()}
    for key, names in [('stars',('оценка','рейтинг','звёзды','звезды','stars','rating')),
                       ('date',('дата','дата отзыва','date')),
                       ('id',('id отзыва','review id','review_id')),
                       ('company',('организация','компания','company')),
                       ('branch',('филиал','branch'))]:
        fields=[i for i,h in enumerate(header) if str(h).strip().lower() in names]
        if not fields:continue
        value=cell(fields[0])
        if key=='date':
            if isinstance(value,date):value=value.isoformat()[:10]
            else:
                for fmt in ('%d.%m.%Y','%d/%m/%Y','%Y-%m-%d'):
                    try:
                        value=datetime.strptime(str(value).strip().split(' ')[0],fmt).date().isoformat()
                        break
                    except ValueError:pass
        if key=='stars' and str(value) in ('1.0','2.0','3.0','4.0','5.0'):value=int(value)
        if str(value).strip():result[key]=str(value).strip()
    return result


def table(rows,field=None):
    rows=[list(r) for r in rows if any(x is not None and str(x).strip() for x in r)]
    if not rows:return []
    def norm(s):return ' '.join(str(s).casefold().replace('ё','е').split())
    allowed={norm(field)} if field else {'отзыв','отзывы','текст','текст отзыва','комментарий','обратная связь','отзыв клиента','отзыв ученика','отзыв о курсе','feedback','comment','review','text','review text'}
    for i,r in enumerate(rows[:15]):
        indexes=[k for k,h in enumerate(r) if norm(h) in allowed]
        if len(indexes)>1:fail('Несколько колонок с отзывами. Укажите REVIEW_COLUMN.')
        if indexes:
            j=indexes[0]
            return [review_record(row,r,j) for row in rows[i+1:]]
    fail('Столбец с отзывами не найден. Укажите заголовок через REVIEW_COLUMN или добавьте заголовок «Отзыв».')

def load(source, *, sheet_name=None, column=None):
    remote='://' in source
    field=os.getenv('REVIEW_COLUMN') if column is None else column
    if remote:
        text=google(source)
        if isinstance(text,list):return table(text,field)
        ext='.csv'
    else:
        p=Path(source);ext=p.suffix.lower()
        if ext=='.xlsx':
            try:from openpyxl import load_workbook
            except ImportError:fail('Для XLSX установите openpyxl или используйте CSV.')
            wb=load_workbook(p,read_only=True,data_only=True,keep_links=False)
            try:
                sheet=os.getenv('REVIEW_SHEET') if sheet_name is None else sheet_name
                if not sheet and len(wb.sheetnames)>1:fail('Укажите REVIEW_SHEET. Вкладки: '+', '.join(wb.sheetnames))
                if sheet and sheet not in wb.sheetnames:fail('Вкладка не найдена')
                ws=wb[sheet] if sheet else wb.worksheets[0]
                if (ws.max_row or 0)>50000 or (ws.max_column or 0)>256:fail('Разделите большую таблицу.')
                if (ws.max_column or 1)*(ws.max_row or 1)>1000000:fail('Разделите большую таблицу.')
                def bounded():
                    cells=0
                    for i,row in enumerate(ws.values):
                        cells+=len(row)
                        if i>=50000 or cells>1000000:fail('Разделите большую таблицу.')
                        yield row
                return table(bounded(),field)
            finally:wb.close()
        if ext not in ('.csv','.tsv','.txt','.json'):fail('Нужен JSON, CSV, TSV, XLSX, TXT или ссылка Google Таблиц.')
        try:text=p.read_text('utf-8-sig')
        except UnicodeDecodeError:text=p.read_text('cp1251')
        if ext=='.json':
            obj=json.loads(text)
            rows=obj if isinstance(obj,list) else obj['reviews']
            if not isinstance(rows,list):fail('Ожидался массив reviews')
            if rows and not any(isinstance(r,str) or isinstance(r,dict) and 'text' in r for r in rows):fail('В JSON не найдено поле text.')
            return [{'text':r} if isinstance(r,str) else r for r in rows]
        if ext=='.txt':
            return [{'text':r.strip()} for r in re.split(r'\n\s*\n',text) if r.strip()]
    sep=',' if remote else '\t' if ext=='.tsv' else None
    if not sep:
        try:sep=csv.Sniffer().sniff(text[:32000],delimiters=',;\t').delimiter
        except csv.Error:sep=max(',;\t',key=lambda x:text.strip().split('\n')[0].count(x))
    return table(csv.reader(io.StringIO(text,newline=''),delimiter=sep),field)

if __name__=='__main__':
    source,dest=sys.argv[1:]
    rows=load(source)
    Path(dest).write_text(json.dumps({'reviews':rows},ensure_ascii=False),encoding='utf8')
    print('Строк:',len(rows))