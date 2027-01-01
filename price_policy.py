"""Apply the advertiser's verified price to local search copy, never invent a price."""
import re
from html import escape
from ad_fields import decorate, valid

OPTIONS = {
    "price_mode": ("Показ подтверждённой цены", {"all":"Во всех группах, как раньше","smart":"По намерению покупателя","off":"Без автоматической вставки"}),
    "price_type": ("Условия расчёта", {"fixed":"Фиксированная цена","variable":"Индивидуальный расчёт, сумму не вставлять"}),
    "price_market": ("Сравнение одинаковых предложений", {"unknown":"Нет сопоставимых цен","lower":"Наша цена ниже","higher":"Наша цена выше","same":"Примерно одинаковая"}),
    "price_goal": ("Цель показа", {"normal":"Получать обращения","filter":"Отсеять заявки вне бюджета"}),
    "price_history": ("Что выгоднее по продажам и марже в сопоставимых тестах", {"unknown":"Данных мало","show":"С ценой","hide":"Без цены"}),
}


def settings(values):
    return {key:values.get(key) if values.get(key) in opts else next(iter(opts))
            for key,(_,opts) in OPTIONS.items()}


def form(values):
    current=settings(values)
    fields=[]
    for key,(title,opts) in OPTIONS.items():
        choices=''.join(f'<option value="{v}" {"selected" if current[key]==v else ""}>{text}</option>' for v,text in opts.items())
        fields.append(f'<label>{title}<select name="{key}">{choices}</select></label>')
    return fields[0]+'<details><summary>Настроить выбор цены для Поиска</summary>'+''.join(fields[1:])+'<p>Сравнение и итоги тестов укажите вручную. Проверьте суммы в собственных текстах отдельно. Для РСЯ и видео в режиме по намерению цена не подставляется.</p></details>'


def decision(segment,terms,data):
    if data["price_type"]=="variable":
        return "hide","Стоимость зависит от условий заказа."
    if data["price_mode"]=="off":
        return "hide","Вставка отключена."
    scope=[x.strip().casefold() for x in data.get("price_scope","").split("|")]
    if data["price_history"]!="unknown" and scope==[data.get("niche","").strip().casefold(),data.get("geography","").strip().casefold(),segment.casefold()]:
        return data["price_history"],"По указанным результатам прошлых тестов продаж и маржи."
    if segment=="Стоимость":
        return "show","Покупатель прямо спрашивает цену."
    text=' '.join(terms).casefold()
    if re.search(r'отзыв|рейтинг|срочн|экстренн|круглосуточ|прямо сейчас',text):
        return "hide","В запросах важнее доверие или срочность."
    if data["price_goal"]=="filter":
        return "show","Цена помогает заранее уточнить доступный бюджет."
    if re.search(r'недорог|деш[её]в|бюджетн',text):
        if data["price_market"]=="lower":
            return "show","Цена ниже сопоставимых предложений по данным брифа."
        return "hide","Выгода относительно конкурентов не подтверждена."
    if segment in ("Заказ","Запись"):
        return "test","Сравните варианты по оплатам, качеству заявок и марже."
    return "hide","В группе нет явного запроса цены."


def apply(draft,data):
    offer=f'Цена — {data["price"]} ₽.'
    notes=[]
    for group in draft["Сегменты по намерению · гипотезы"]:
        name=group["Сегмент"]
        rule,why=decision(name,group["Фразы"],data)
        ads=[ad for ad in draft["Варианты объявлений"] if ad["Сегмент"]==name and ad["Запросы"]==group["Фразы"]]
        if rule=="test" and len(ads)<2:
            rule,why="hide","Для сравнения нужен второй вариант."
        if rule!="hide":
            group["Предложение"]=offer+" "+group["Предложение"]
        for i,ad in enumerate(ads):
            show=rule=="show" or (rule=="test" and i%2==0)
            if show:
                body=offer+" "+ad["Текст"]
                ad["Текст"]=body if valid(body,81,23) else offer+" Уточните условия."
                decorate(ad,draft["Регион"])
            ad["Автовставка цены"]=show
        label={"show":"с ценой","hide":"без вставки","test":"с ценой и без"}[rule]
        notes.append(f"{name} · {label}. {why}")
    draft["Показ цены"]=notes


def summary(draft):
    rows=draft.get("Показ цены",[])
    return '<h4>Цена в объявлениях Поиска</h4>'+''.join('<p>'+escape(row)+'</p>' for row in rows) if rows else ''
