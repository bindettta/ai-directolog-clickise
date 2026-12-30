import argparse, json, os, re, stat
from pathlib import Path
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError

class Stop(HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None

def secret(name):
    if not re.fullmatch('[a-z0-9-]+', name):
        raise ValueError
    file = Path.home()/'.secrets'/name
    info = file.lstat()
    if not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode)!=0o600 or info.st_uid!=os.getuid():
        raise PermissionError
    value=file.read_text().strip()
    if not value or not value.isascii() or any(c.isspace() for c in value):
        raise ValueError
    return value

def check(service, cfg, live=False, phrase=None):
    prefix=cfg['prefix']+'-'
    direct=service in ('direct','business')
    word=service=='wordstat'
    key=secret(prefix+('direct-token' if direct else 'wordstat-key' if word else service+'-token'))
    headers={'Authorization':('Bearer ' if direct else 'Api-Key ' if word else 'OAuth ')+key}
    def call(url,data=None):
        req=Request('https://'+url,json.dumps(data).encode() if data else None,
                    dict(headers,**{'Content-Type':'application/json'}))
        with build_opener(Stop).open(req,timeout=12) as res:
            obj=json.load(res)
        if 'error' in obj:
            raise RuntimeError
        return obj
    if word:
        folder=secret(prefix+'wordstat-folder-id')
    if not live or word and not phrase:
        return 'только локальная проверка файлов'
    if direct:
        if cfg.get('login'):
            headers['Client-Login']=cfg['login']
        path,field=('v5/campaigns','Campaigns') if service=='direct' else ('v501/businesses','Businesses')
        params={'FieldNames':['Id'],'Page':{'Limit':1000}}
        if service=='direct':
            params['SelectionCriteria']={}
        result=call('api.direct.yandex.com/json/'+path,{'method':'get','params':params})['result']
        return len(result[field])
    if word:
        return len(call('searchapi.api.cloud.yandex.net/v2/wordstat/topRequests',
                        dict(folderId=folder,phrase=phrase,numPhrases='10'))['results'])
    if service=='disk':
        call('cloud-api.yandex.net/v1/disk?fields=total_space')['total_space']
        return 'OK'
    if service=='webmaster':
        base='api.webmaster.yandex.net/v4/user'
        return len(call(base+'/'+str(int(call(base)['user_id']))+'/hosts')['hosts'])
    base='api-metrika.yandex.net/management/v1/'
    counters=call(base+'counters?per_page=1000')['counters']
    if cfg.get('counter'):
        cid=int(cfg['counter'])
        if not any(int(c['id'])==cid for c in counters):
            raise LookupError
        goals=call(base+f'counter/{cid}/goals')['goals']
        if cfg.get('goal') and not any(int(g['id'])==int(cfg['goal']) for g in goals):
            raise LookupError
        return f'целей {len(goals)}'
    return len(counters)

if __name__=='__main__':
    services='direct metrika business disk webmaster wordstat'.split()
    parser=argparse.ArgumentParser()
    parser.add_argument('config',type=Path)
    parser.add_argument('services',nargs='+',choices=services)
    parser.add_argument('--live',action='store_true')
    parser.add_argument('--paid-phrase')
    args=parser.parse_args()
    cfg=json.loads(args.config.read_text())
    failed=False
    for name in args.services:
        try:
            print(name,check(name,cfg,args.live,args.paid_phrase))
        except Exception as exc:
            print(name, 'HTTP '+str(exc.code) if isinstance(exc,HTTPError) else type(exc).__name__)
            failed=True
    raise SystemExit(int(failed))
