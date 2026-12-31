"""Compare attributed observations locally. Never fetch user-supplied evidence links."""
import re
from collections import defaultdict

SOURCES = ('сайт','реклама','keys.so','карты','2гис','отзыв','вордстат','выдача','pagespeed')
TOPICS = {'цена':r'цен|стоим|₽|рубл','срок':r'быстр|срок|час|минут|дня|дней',
          'локация':r'рядом|близко|парков|метро','доверие':r'отзыв|рекоменд|гарант|сертифик',
          'запись':r'запис|онлайн|звон','доставка':r'достав','сервис':r'вежлив|отношени|обслужив'}
CHOICE = re.compile(r'\b(?:выбрал[аи]?|обратил(?:ся|ась|ись)|приш[её]л|пришли|записал(?:ся|ась|ись))\b.{0,65}?(?:потому что|из-за|по совету|по рекомендации|так как|за то, что)',re.I)
PRICE = re.compile(r'(?<!\d)\d[\d \u00a0]{0,12}(?:[.,]\d{1,2})?\s*(?:₽|руб\b)',re.I)


def choice(text):
    return next((m for m in CHOICE.finditer(text)
                 if not re.search(r'\bне\s*$',text[:m.start()],re.I)), None)


def compare(raw, own):
    groups=defaultdict(dict)
    for i,line in enumerate(raw.splitlines(),1):
        if not line.strip():
            continue
        parts=[s.strip() for s in line.split('|',3)]
        if len(parts)!=4 or not all(parts) or parts[1].lower() not in SOURCES or len(parts[0])>100 or len(parts[2])>250:
            return [f'Строка {i}. Нужны компания, источник из списка, ссылка или ID и наблюдение через |.']
        name,source,ref,quote=parts
        groups[name][source.lower(),ref,' '.join(quote.casefold().split())]=quote
        if len(groups)>20 or sum(map(len,groups.values()))>200:
            return ['Разделите выборку на части до 20 компаний и 200 наблюдений.']
    out=[]
    coverage=defaultdict(list)
    for name,records in groups.items():
        topics=defaultdict(set)
        prices=defaultdict(set)
        sources=set()
        reasons=[]
        for (src,ref,_),quote in records.items():
            sources.add(src)
            for topic,pattern in TOPICS.items():
                if re.search(pattern,quote,re.I):
                    topics[topic].add(src)
            if src in ('сайт','реклама','keys.so'):
                prices[src].update(re.sub(r'\s','',m).lower().split('₽')[0].split('руб')[0].replace(',','.') for m in PRICE.findall(quote))
            if src in ('отзыв','карты','2гис') and (match:=choice(quote)):
                reasons.append(f'{src} · {ref} · «{quote[match.start():match.end()+140]}»')
        out.append(f'{name} · наблюдений {len(records)} · источники: '+', '.join(sorted(sources)))
        for (src,ref,_),quote in records.items():
            out.append(f'{src} · {ref} · {quote[:220]}')
        for topic,seen in sorted(topics.items()):
            if seen & {'сайт','реклама','keys.so'}:
                coverage[topic].append(name)
            if len(seen)>1:
                out.append(f'Тема «{topic}» встречается в нескольких источниках: '+', '.join(sorted(seen)))
        for src in ('реклама','keys.so'):
            extra=prices[src]-prices['сайт']
            if extra and prices['сайт']:
                out.append(f'Сверьте тариф и условия. В {src} указано {", ".join(sorted(extra))} ₽, на сайте найдено {", ".join(sorted(prices["сайт"]))} ₽.')
        out.extend('Возможная причина выбора, проверьте контекст · '+r for r in reasons)
        if not reasons:
            out.append('Явную причину выбора по словарю не нашли. Похвала после покупки сама по себе её не объясняет.')
        if own:
            gaps=[t for t,v in topics.items() if len(v)>1 and not re.search(TOPICS[t],own,re.I)]
            if gaps:
                out.append('Проверьте на своём первом экране темы: '+', '.join(gaps)+'. Сначала подтвердите условия у владельца.')
        if 'сайт' not in sources:
            out.append('Нужен первый экран сайта для сверки с рекламой.')
    if len(groups)>1:
        summary=['Сравнение упоминаний в рекламе и на сайтах. Отсутствие текста не означает отсутствие услуги.']
        for topic,names in sorted(coverage.items(),key=lambda item:-len(item[1])):
            summary.append(f'{topic} · {len(names)} из {len(groups)} точек в выборке · '+', '.join(names))
        if coverage:
            out=summary+out
    if out:
        out.append('Совпадение тем не доказывает преимущество. Сверьте филиал, даты, отрицания и состав услуги. Проверяйте одну гипотезу по цене оплаченного заказа в CRM.')
    return out
