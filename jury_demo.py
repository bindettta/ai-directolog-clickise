"""Stateless jury rehearsal. Only local calculations and packaged samples."""
from html import escape
from pathlib import Path
from urllib.parse import parse_qs
import re
import app
from campaign_checks import risk_note, RISKS, apply_price
from decision_math import calculate
from network_transfer import prepare
from integrations.yandex_direct.search_plan import rehearse

CASES = ("Ремонт велосипедов", "Доставка цветов", "Химчистка мебели")


def build(index, price):
    niche = CASES[index].lower()
    data = dict(app.jury_sample(), niche=niche, project="demo", price=price,
                phrases=niche+"\n"+niche+" цена", rsya_terms=niche, exclusions="", benefit="", callouts="", links="")
    draft = app.build(app.Brief(**{k:data[k] for k in app.FIELDS}), phrases=data["phrases"])
    apply_price(draft, price)
    draft["Версия брифа"] = app.revision(data)
    draft["Расширения для всех вариантов · на проверку"] = app.extensions(data)
    draft["Полнота объявления"] = app.coverage(draft, data)
    app.preflight.prepare(draft,data,data,{}, {})
    for task in draft["ТЗ на креативы"]:
        task["Цена"] = price+" ₽"
    layout = draft["Структура кампаний"] = app.assemble(draft)
    app.search_plan.preview(layout,data,data["region"])
    search, network = layout["Кампании"]
    network["Пакет РСЯ для проверки"] = app.network_review(network,data["website"],data["region"])
    ad = search["Пакет Поиска для проверки"][0]["TextAds"][0]
    groups = prepare(draft,ad["Title"],ad["Text"],"sample-only")
    summary = rehearse(groups,2,lambda _,rows:[{"Id":i+1} for i in range(len(rows))])
    return draft,ad,summary


def samples():
    return Path(__file__).with_name("jury_samples.txt").read_text().strip().split("|")


def frame(index):
    source = samples()[index]
    return (app.rsya_frames.PAGE + '<script>const sample=new Image();sample.onload=()=>show(sample);sample.src="'+source+'";</script>').encode()


def page(query):
    args = parse_qs(query)
    def number(key, default, low, high):
        raw = args.get(key,[str(default)])[0]
        if not re.fullmatch(r"[0-9]{1,9}",raw) or not low <= int(raw) <= high:
            raise ValueError
        return int(raw)
    i = number("case",0,0,2)
    price = str(number("price",2300,1,999999999))
    spend = number("spend",10500,0,99999999)
    leads = number("leads",10,0,9999999)
    risk = args.get("risk",["lag"])[0]
    if risk not in RISKS and risk != "none":
        raise ValueError
    import review_gate
    orders = number("orders",min(3,leads),0,leads)
    margin = number("margin",4000,0,999999999)
    _, economics = review_gate.review(dict(economy=f"{spend}|200|2|500|{leads}|{orders}|{margin}"))
    old,before,_ = build(i,"1500")
    draft,ad,summary = build(i,price)
    search,network = draft["Структура кампаний"]["Кампании"]
    task = network["Пакет РСЯ для проверки"][0]["Задание"]
    totals = calculate(dict(before="8400",previous="12",spend=str(spend),current=str(leads),
                            limit="10000",pending=str(int(risk=="lag"))))
    diagnosis = app.diagnose(spend,700,leads,risk!="lag",False,stable=False,verified=False)
    if spend>=10000:
        diagnosis = "Новые расходы требуют согласования."
    diagnosis = risk_note({"risk_"+risk:1},diagnosis,spend,700,leads)
    def option(key,label,selected):
        return f'<option value="{key}" {"selected" if key==selected else ""}>{label}</option>'
    choices = ''.join(option(j,label,i) for j,label in enumerate(CASES))
    risks = ''.join(option(k,v[0],risk) for k,v in RISKS.items())+option("none","Нет отмеченных рисков",risk)
    def card(row):
        return f'<b>{escape(row["Title"])}</b><p>{escape(row["Text"])}</p>'
    pictures = samples()
    gallery = ''.join(f'<div><img src="{src}" alt="Реклама веломастерской · {name}"><b>{name}</b> · <a href="/rsya-frames?sample={j}" target="_blank" rel="noopener">Открыть в редакторе</a></div>'
                      for j,(src,name) in enumerate(zip(pictures,("Nano Banana 3","GPT Image 2"))))
    changed = old["Версия брифа"] != draft["Версия брифа"]
    return f"""<!doctype html><html lang="ru"><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>Clickise · Проверка кампании</title><style>
*{{box-sizing:border-box}}body{{background:#edf3f2;color:#123238;font:17px/1.5 system-ui;margin:0 auto;padding:24px 14px;max-width:950px}}
section,header{{background:white;padding:clamp(16px,4vw,32px);border-radius:20px;margin:16px 0}}header,button{{background:#074c49;color:white}}
h1,h2{{line-height:1.2;margin:8px 0 16px}}.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,260px),1fr));gap:16px}}
.grid div,aside{{background:#eff6f4;border-radius:12px;padding:14px}}aside{{margin-top:16px;border-left:5px solid #efae35}}
button,select,input{{width:100%;font:inherit;border:1px solid #acc7c3;border-radius:10px;padding:11px;margin:5px 0 14px}}
button{{cursor:pointer;margin-bottom:0;font-weight:650}}a{{color:#076460}}img{{width:100%;border-radius:10px}}summary{{cursor:pointer}}
</style><a href="/">← Полный бриф</a> · <a href="/#studio">Редактор видео</a><header>CLICKISE · ДЕМО ДЛЯ ЖЮРИ<h1>Что изменится, если поднять цену?</h1>
Выберите бизнес и пересчитайте кампанию. Учебные данные, без записи в Директ и без платных запросов.</header>
<form method=get action="/demo#result"><section><div class=grid><label>Бизнес<select name=case>{choices}</select></label>
<label>Новая цена услуги, ₽<input type=number min=1 max=999999999 name=price required value={price}></label>
<label>Расход за неделю, ₽<input type=number name=spend min=0 max=99999999 required value={spend}></label>
<label>Заявки за неделю<input type=number name=leads min=0 max=9999999 required value={leads}></label>
<label>Оплаты из заявок<input type=number min=0 name=orders value={orders}></label>
<label>Маржа с заказа до рекламы, ₽<input type=number min=0 name=margin value={margin}></label></div>
<label>Что могло повлиять на результат<select name=risk>{risks}</select></label><button>Пересчитать кампанию</button></section></form>
<section><h2>Экономика недели</h2>{escape(economics[0])}<p>Включены 200 ₽ на API и два часа работы по 500 ₽. Учебные значения. Учитываем одну оплату на заявку.</p></section>
<section id=result><small>01 / ОБЪЯВЛЕНИЯ</small><h2>{CASES[i]} · Новороссийск</h2>
<div class=grid><div>Было · 1 500 ₽<hr>{card(before)}</div><div>Новый расчёт<hr>{card(ad)}</div></div>
<aside>{"Версия брифа изменилась. Объявления и изображения нужно согласовать заново." if changed else "Цена не изменилась."}</aside>
<p>Предложение · {escape(draft["Сегменты по намерению · гипотезы"][0]["Предложение"])}</p></section>
<section><small>02 / ПЕРЕДАЧА</small><h2>Проверка двух каналов</h2>
<p>Регион 970 · лимит 10 000 ₽ в неделю</p><b>Поиск · {search["На неделю"]} ₽</b><p>{search["Пробная сборка"]}</p>
<b>РСЯ · {network["На неделю"]} ₽</b><p>{summary} Имитация с учебным ID изображения.</p>
<details><summary>Что проверить перед запуском</summary><ul>{''.join('<li>'+escape(x)+'</li>' for x in draft["Перед запуском"]["Открытые вопросы"])}</ul></details></section>
<section><small>03 / КРЕАТИВЫ</small><h2>Задание для РСЯ</h2><p>{escape(task["Продукт"])} · {task["Цена"]} · {task["Сюжет"]}. Цена для сверки, без надписи на фото.</p>
<details><summary>Требования к четырём форматам</summary><p>{task["Требования к макетам"]}</p></details>
<h3>Сравнение моделей · веломастерская</h3><p>Два сохранённых результата одного задания. Это отдельный пример для всех трёх бизнесов. Выберите вариант для проверки четырёх форматов.</p>
<div class=grid>{gallery}</div><p><a href="/rsya-frames" target="_blank" rel="noopener">Проверить кадрирование и площадь текста ↗</a></p></section>
<section><small>04 / КОНТРОЛЬ БЮДЖЕТА</small><h2>Стоимость заявки и лимит</h2>
{''.join('<p>'+escape(line)+'</p>' for line in totals)}<aside>{escape(diagnosis)}</aside>
<h3>Проверить автостоп и журнал</h3><p>В полном брифе откройте пример Поиска и РСЯ, включите автостоп и внесите расход 10 500 ₽. При лимите 10 000 ₽ проверьте блокировку передачи и историю действий.</p>
<p><a href="#">Изменить условия ↑</a> · <a href="/insights#report">Открыть отчёты</a></p></section></html>""".encode()
