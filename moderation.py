"""Private operator actions. Activation is opt-in. No budget increase."""
import os
import time
import math
import launch_safety
import json
import secrets
from html import escape
from datetime import date
from integrations.config import secret
from integrations.yandex_direct.client import YandexDirectClient
from integrations.yandex_direct.draft_campaign import ENDPOINT
from projects import Project
from launch_flow import event


def register(store, version, campaign, name, groups, prefix, source=None, key=None):
    total = sum(len(g["TextAds"]) for g in groups)
    ids = []
    for pos in range(0,total,10):
        ids.extend((source or store).get(key or version,prefix+str(pos)) or [])
    if not ids or len(ids)!=total or len(set(ids))!=total or not all(type(i)==int and i>0 for i in ids):
        raise ValueError("Неполный список объявлений")
    state=store.get("current","control") or {}
    channel="РСЯ" if source else "Поиск"
    cap=state.get("split",{}).get(channel,0)
    store.put("current","direct_"+str(campaign),dict(version=version, campaign=campaign, name=name, ids=ids,cap=cap,groups=groups))
    campaigns=store.get("current","direct_ids") or []
    store.put("current","direct_ids",list(dict.fromkeys(campaigns+[campaign])))
    event(store,f"Черновик №{campaign} · {total} объявлений")


def request(api, service, method, params):
    response=api.http.post(api.base_url+"/"+service,api._headers,{"method":method,"params":params})
    result=response.get("result")
    if response.get("error") or not result or result.get("LimitedBy"):
        raise ValueError("Не получен полный ответ Директа")
    return result


def action(api,service,method,ids):
    results=request(api,service,method,{"SelectionCriteria":{"Ids":ids}})[method.title()+"Results"]
    if len(results)!=len(ids) or any(row.get("Errors") or row.get("Warnings") or row.get("Id")!=idx
                                    for row,idx in zip(results,ids)):
        raise ValueError("Проверьте результат в Директе")


def inspect_campaign(api,item):
    row,=request(api,"campaigns","get",{"SelectionCriteria":{"Ids":[item["campaign"]]},
                 "FieldNames":["Id","Name","State","Status","StartDate"]})["Campaigns"]
    if row["Id"]!=item["campaign"] or row["Name"]!=item["name"]:
        raise ValueError("Не совпадают данные кампании")
    return row


def snapshot(api,item,ad_status="DRAFT",*,first=False):
    cid=item["campaign"]
    campaign,=request(api,"campaigns","get",dict(SelectionCriteria={"Ids":[cid]},
        FieldNames=["Id","Name","StartDate","EndDate","State","Status","DailyBudget","TimeTargeting","NegativeKeywords"]+(["Currency","Statistics"] if first else []),
        UnifiedCampaignFieldNames=["BiddingStrategy","CounterIds","Settings","TrackingParams"]))["Campaigns"]
    if (campaign["Id"]!=cid or campaign["Name"]!=item["name"] or campaign["State"]!="SUSPENDED"
            or not campaign["UnifiedCampaign"]["BiddingStrategy"]):
        raise ValueError("Кампания изменилась")
    def rows(service,key,fields,**kwargs):
        result=request(api,service,"get",dict(SelectionCriteria={"CampaignIds":[cid]},FieldNames=fields,**kwargs))[key]
        if not result or any(r["CampaignId"]!=cid for r in result):
            raise ValueError("Нет полных данных")
        return sorted(result,key=lambda r:r["Id"])
    groups=rows("adgroups","AdGroups",["Id","CampaignId","Name","RegionIds","NegativeKeywords"])
    terms=rows("keywords","Keywords",["Id","CampaignId","AdGroupId","Keyword","Bid","ContextBid"])
    ads=rows("ads","Ads",["Id","CampaignId","AdGroupId","Status"],
        TextAdFieldNames=["Title","Title2","Text","Href","DisplayUrlPath","AdImageHash","SitelinkSetId","AdExtensions"])
    if [a["Id"] for a in ads]!=sorted(item["ids"]) or any(a["Status"]!=ad_status for a in ads):
        raise ValueError("Изменился состав черновика")
    expected=item.get("groups",[])
    if not expected or len(groups)!=len(expected):
        raise ValueError("Не хватает согласованных групп")
    pos=0
    by_id={a["Id"]:a for a in ads}
    for packet in expected:
        subset=item["ids"][pos:pos+len(packet["TextAds"])]
        pos+=len(subset)
        gid=by_id[subset[0]]["AdGroupId"]
        group,=[g for g in groups if g["Id"]==gid]
        if (group["Name"]!=packet["AdGroup"]["Name"] or sorted(group["RegionIds"])!=sorted(packet["AdGroup"]["RegionIds"])
                or sorted(t["Keyword"] for t in terms if t["AdGroupId"]==gid)!=sorted(packet["Keywords"])):
            raise ValueError("Изменились условия показа")
        for idx,ad in zip(subset,packet["TextAds"]):
            current=by_id[idx]
            if current["AdGroupId"]!=gid or any((current["TextAd"].get(k) or "")!=(ad.get(k) or "")
                    for k in ("Title","Title2","Text","Href","DisplayUrlPath","AdImageHash")):
                raise ValueError("Содержание объявления изменилось")
    return dict(campaign=campaign,groups=groups,keywords=terms,ads=ads)


def execute(store,api,item,operation,token=""):
    campaign=item["campaign"]
    if api.client_login!=store.key[0] or item!=store.get("current","direct_"+str(campaign)):
        raise ValueError("Другой кабинет или проект")
    row=inspect_campaign(api,item)
    if operation=="stop":
        store.put("current",f"launch_check_{campaign}",None)
        if row["State"]!="SUSPENDED":
            action(api,"campaigns","suspend",[campaign])
        if inspect_campaign(api,item)["State"]!="SUSPENDED":
            raise ValueError("Остановка не подтверждена")
        event(store,f"Остановлена кампания №{campaign}")
        return "Остановка подтверждена Директом."
    state=store.get("current","control") or {}
    if operation not in ("inspect","moderate") or state.get("status")!="Согласовано" or state.get("version")!=item["version"]:
        raise ValueError("Нужна актуальная версия")
    if row["State"]!="SUSPENDED" or date.fromisoformat(row["StartDate"])<=date.today():
        raise ValueError("Сначала остановите кампанию и проверьте будущую дату начала")
    import review_gate
    review_gate.review(store.get("current", "brief") or {})
    current=snapshot(api,item)
    key="inspection_"+str(campaign)
    if operation=="inspect":
        nonce=secrets.token_urlsafe(24)
        store.put("current",key,[nonce,item["version"],current])
        return ("<h2>Проверьте фактические условия, ставки и материалы</h2><pre style='white-space:pre-wrap'>"+
                escape(json.dumps(current,ensure_ascii=False,indent=2))+"</pre>"+form(store,campaign,nonce))
    approval=store.get("current",key)
    if not token or approval!=[token,item["version"],current] or store.get("current","control")!=state:
        raise ValueError("Повторите сверку в Директе")
    store.claim(key,approval)
    store.reserve("moderation-"+str(campaign))
    event(store,f"Запрос модерации №{campaign}")
    action(api,"ads","moderate",item["ids"])
    event(store,"Передано на модерацию")
    if inspect_campaign(api,item)["State"]!="SUSPENDED":
        raise ValueError("Сверьте состояние кампании")
    store.put("current",f"submitted_{campaign}",item)
    return "Директ принял запрос модерации. Показы остановлены."


def submit(values):
    account=values["account"]
    if account=="demo" or account!=os.getenv("CLICKISE_MODERATION_LOGIN"):
        raise ValueError
    store=Project(account,values["project"])
    item=store.get("current","direct_"+str(int(values["campaign_id"])))
    if not item or values["confirm"]!=item["name"] or values["version"]!=item["version"]:
        raise ValueError
    key="guard_"+str(item["campaign"])
    if values["operation"] in ("arm","notify","disarm"):
        state=store.get("current","control") or {}
        rule=None
        if values["operation"]!="disarm":
            limit=int(values.get("cap",""))
            if state.get("version")!=item["version"] or state.get("status")!="Согласовано" or not 0<limit<=item["cap"]:
                raise ValueError
            rule=dict(version=item["version"],campaign=item["campaign"],limit=limit,mode="auto" if values["operation"]=="arm" else "review")
        store.put("current","launch_check_"+str(item["campaign"]),None)
        store.put("current","pulse_"+str(item["campaign"]),None)
        store.put("current",key,rule)
        note=f'№{item["campaign"]} · '+(f'Разрешён автостоп при {limit} ₽ за неделю' if rule else 'Автостоп отключён')
        if values["operation"]=="notify":
            note=f"№{item['campaign']} · ручная проверка при {limit} ₽"
        event(store,note)
        return note
    api=YandexDirectClient(secret("YANDEX_DIRECT_OAUTH_TOKEN"),account,base_url=ENDPOINT)
    if values["operation"] in ("launch_check","activate"):
        return launch_safety.prepare(store,api,item,values.get("launch",""),commit=values["operation"]=="activate")
    return execute(store,api,item,values["operation"],values.get("inspection",""))


def form(store,only=None,nonce="",launch=""):
    account,project=store.key
    if account=="demo" or account!=os.getenv("CLICKISE_MODERATION_LOGIN"):
        return ""
    html=""
    for cid in store.get("current","direct_ids") or []:
        if only and cid!=only:
            continue
        item=store.get("current","direct_"+str(cid))
        rule=store.get("current","guard_"+str(cid))
        status=f'Разрешён до {rule["limit"]} ₽' if rule else "Отключён"
        if rule and rule.get("mode")=="review":
            status=f'Только рекомендация при {rule["limit"]} ₽'
        start=""
        if launch_safety.enabled(account):
            start=('<input type=hidden name=launch value="'+escape(launch)+'"><button name=operation value=activate>Подтверждаю запуск и расход бюджета</button>' if launch else '<button name=operation value=launch_check>Сверить запуск после модерации</button>')
        submit_button=(f'<input type=hidden name=inspection value="{nonce}"><button name=operation value=moderate>Подтверждаю условия и отправку на модерацию</button>'
                       if nonce else '<button name=operation value=inspect>Сверить данные перед модерацией</button>')
        html+=f"""<form method=post action="/moderation"><h3>Директ · №{cid}</h3>
        <input type=hidden name=account value="{escape(account)}"><input type=hidden name=project value="{escape(project)}">
        <input type=hidden name=campaign_id value="{cid}"><input type=hidden name=version value="{escape(item['version'])}">
        <label>Для действия в Директе введите точное название «{escape(item['name'])}»<input required name=confirm></label>
        <button name=operation value=stop>Остановить в Директе</button>
        {submit_button} {start}
        <p>Автостоп в Директе · {status}. Отдельная проверка по расписанию оператора, не непрерывное наблюдение. Расход с понедельника с НДС. Только рублёвый кабинет.</p>
        <label>Лимит кампании, до {item["cap"]} ₽<input name=cap inputmode=numeric></label>
        <button name=operation value=notify>Только рекомендация в журнале</button>
        <button name=operation value=arm>Разрешить приостановку при лимите</button>
        <button name=operation value=disarm>Отключить автостоп</button></form>"""
    return html


def guard(store,api,item,token,today):
    """One explicit scheduled check of an opted-in campaign, Monday through today."""
    from datetime import timedelta
    from performance import campaign_stats
    cid=item["campaign"]
    key=f"guard_{cid}"
    rule=store.get("current",key)
    state=store.get("current","control") or {}
    if (not rule or rule["version"]!=item["version"]
            or api.client_login!=store.key[0] or rule["campaign"]!=cid):
        return "Автостоп не разрешён для текущей версии."
    start=today-timedelta(days=today.weekday())
    store.put("current",f"pulse_{cid}",None)
    try:
        report=campaign_stats(store.key[0],str(start),str(today),token)
    except Exception:
        event(store,f"№{cid} · ошибка отчёта, проверьте расход вручную")
        raise
    if report is not None and cid not in report and rule.get("mode")=="auto" and (
            store.get("current",f"submitted_{cid}")==item and
            not store.get(f"activation-{cid}","reserved") and
            launch_safety.enabled(store.key[0]) and state.get("status")=="Согласовано" and
            state.get("version")==item["version"] and not state.get("spent")):
        row,=request(api,"campaigns","get",dict(SelectionCriteria={"Ids":[cid]},
            FieldNames=["Id","Name","State","Status","StartDate","Currency","Statistics"]))["Campaigns"]
        if launch_safety.unused(row,item,str(today)) and store.get("current",key)==rule:
            store.put("current",f"pulse_{cid}",dict(rule=rule,stamp=time.time(),spent=0,day=str(today),first=True))
            event(store,f"№{cid} · нет строки расхода, Директ подтвердил отсутствие показов и кликов")
            return "Первый запуск требует повторной сверки."
    if not report or cid not in report:
        event(store,f"№{cid} · расход не подтверждён, нужна ручная сверка")
        return "Расход неизвестен."
    cost=report[cid][2]
    event(store,f"№{cid} · расход с НДС {cost} ₽ из {rule['limit']} ₽")
    if not math.isfinite(cost) or cost<0:
        raise ValueError
    if rule.get("mode","auto")!="auto":
        note="Рекомендация: остановить вручную" if cost>=rule["limit"] else "В пределах лимита."
        event(store,f"№{cid} · "+note)
        return note
    if cost<rule["limit"]:
        if store.get("current",key)==rule:
            store.put("current",f"pulse_{cid}",dict(rule=rule,stamp=time.time(),spent=math.ceil(cost),day=str(today)))
        return "В пределах лимита."
    if store.get("current","direct_"+str(cid))!=item:
        return "Условия изменились."
    store.claim(key,rule)
    event(store,f"№{cid} · запрос автоостановки, повтор запрещён до сверки")
    return execute(store,api,item,"stop")


if __name__=="__main__":
    import argparse
    from datetime import datetime
    from zoneinfo import ZoneInfo
    parser=argparse.ArgumentParser(description="Сверить недельный лимит одной разрешённой кампании")
    parser.add_argument("project")
    parser.add_argument("campaign",type=int)
    args=parser.parse_args()
    login=secret("CLICKISE_MODERATION_LOGIN")
    if login=="demo":
        raise ValueError
    store=Project(login,args.project)
    item=store.get("current","direct_"+str(args.campaign))
    token=secret("YANDEX_DIRECT_OAUTH_TOKEN")
    print(guard(store,YandexDirectClient(token,login,base_url=ENDPOINT),item,token,
                datetime.now(ZoneInfo("Europe/Moscow")).date()))
