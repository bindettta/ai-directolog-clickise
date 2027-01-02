"""Owner-only image studio. One worker, bounded in-memory gallery."""
from creative_specs import GUIDE, COMPOSITION
import base64
import json
import secrets
from html import escape
from pathlib import Path
from threading import Thread
from urllib.parse import parse_qs
from urllib.request import Request, urlopen
from urllib.error import HTTPError

MODELS = {'gemini-nano-banana-3':'Nano Banana 3', 'gpt-image-2':'GPT Image 2'}
gallery = []
nonce = secrets.token_urlsafe()
remaining = 10
busy = False
message = ''
last = ''
last_group = ''

def generate(model, prompt):
    key = (Path.home()/'.secrets/clickise-aitunnel').read_text().strip()
    if COMPOSITION not in prompt:
        prompt += " " + COMPOSITION
    params = dict(model=model, prompt=prompt, n=1)
    if model == 'gpt-image-2':
        params.update(size='1024x1024', quality='low')
    else:
        params.update(resolution='1K', aspect_ratio='1:1')
    req = Request('https://api.aitunnel.ru/v1/images/generations', json.dumps(params).encode(),
                  {'Authorization':'Bearer '+key, 'Content-Type':'application/json'})
    import service_costs
    ticket=service_costs.begin(model)
    with urlopen(req, timeout=180) as response:
        result=json.loads(response.read(16000000))
        service_costs.finish(ticket,result)
        raw = base64.b64decode(result['data'][0]['b64_json'], validate=True)
    for signature, fmt in [(b'\x89PNG\r\n\x1a\n','png'), (b'\xff\xd8\xff','jpeg'), (b'RIFF','webp')]:
        if raw.startswith(signature) and (fmt != 'webp' or raw[8:12]==b'WEBP'):
            return fmt, raw
    raise ValueError('Unexpected image format')

def run(model, prompt, group):
    global busy, message, gallery
    try:
        fmt, raw = generate(model, prompt)
        gallery = [(group, MODELS[model], prompt, fmt, raw)] + gallery[:3]
        message = 'Готово. Проверьте текст и детали перед размещением.'
    except HTTPError as exc:
        message = f'AITunnel вернул ошибку {exc.code}. Проверьте баланс и доступ к модели.'
    except Exception:
        message = 'Картинка не получена. Перед повтором проверьте списание в AITunnel.'
    finally:
        busy = False

def handle(h):
    global nonce, remaining, busy, last, last_group
    if h.command == 'POST':
        try:
            size = int(h.headers.get('Content-Length',0))
            if not 0 < size <= 18000:
                return h.send_error(413)
            data = parse_qs(h.rfile.read(size).decode(), max_num_fields=6)
            prompt = data['prompt'][0].strip()
            if 'prepare' in data:
                if not 1 <= len(prompt) <= 1500 or len(data['prepare'][0]) > 220:
                    return h.send_error(400)
                return page(h, prompt, data['prepare'][0])
            group = data.get('group', [''])[0][:220]
            model = data['model'][0]
            if model not in MODELS or not 1 <= len(prompt) <= 1500 or data['pay'] != ['yes']:
                return h.send_error(400)
            if busy or not remaining or data['nonce'] != [nonce]:
                return h.send_error(409)
        except (KeyError, ValueError):
            return h.send_error(400)
        nonce = secrets.token_urlsafe()
        remaining -= 1
        busy, last, last_group = True, prompt, group
        Thread(target=run, args=(model,prompt,group), daemon=True).start()
        h.send_response(303)
        h.send_header('Location','/owner/creatives')
        return h.end_headers()
    return page(h, last, last_group, True)


def page(h, prompt_text, group, follow=False):
    waiting = busy
    options = ''.join(f'<option value="{k}">{v}</option>' for k,v in MODELS.items())
    cards = ''
    for label, name, prompt, fmt, raw in gallery:
        src = 'data:image/'+fmt+';base64,'+base64.b64encode(raw).decode()
        cards += f'<article><h2>{escape(label)} · {name}</h2><img src="{src}" alt="Креатив РСЯ"><p>{escape(prompt)}</p><a download="rsya.{fmt}" href="{src}">Скачать изображение</a></article>'
    refresh = '<meta http-equiv="refresh" content="5">' if waiting and follow else ''
    status = 'Рисую… Страница обновится сама.' if waiting else message
    return h.reply(f"""<!doctype html><meta charset=utf-8>{refresh}<meta name=viewport content="width=device-width,initial-scale=1">
<title>Креативы РСЯ</title><style>body{{margin:32px auto;padding:0 16px;max-width:760px;background:#f4f2fa;color:#241934;font:17px/1.5 system-ui}}form,article{{background:white;padding:22px;border-radius:20px;margin:18px 0}}textarea,select,button,img{{width:100%;box-sizing:border-box;border-radius:10px;font:inherit}}textarea,select,button{{padding:12px;margin:10px 0}}button{{background:#5936ac;color:white;border:0}}button:disabled{{opacity:.45}}p{{overflow-wrap:anywhere}}</style>
<a href="/owner/center">← Центр управления</a><h1>Креативы РСЯ</h1><strong>{status}</strong>
<p>{GUIDE}</p><h2>{escape(group)}</h2><form method=post><input type=hidden name=group value="{escape(group)}"><input type=hidden name=nonce value="{nonce}"><label>Модель · квадрат 1:1<select name=model>{options}</select></label>
<label>Сюжет, фирменные цвета и надпись<textarea name=prompt required maxlength=1500 rows=9 placeholder="Вставьте сюжет из задания РСЯ. Укажите товар, фон и точный текст.">{escape(prompt_text)}</textarea></label>
<p>Осталось запусков до перезапуска сервиса — {remaining} из 10. Ошибки тоже учитываются.</p>
<label><input required type=checkbox name=pay value=yes> Подтверждаю отправку текста в AITunnel и оплату по тарифу модели</label>
<button {'disabled' if waiting or not remaining else ''}>Создать одно изображение</button></form>
<a href="/rsya-frames" target="_blank" rel="noopener">Подготовить скачанное фото в четырёх форматах · вход жюри</a><p>Сохраните нужные варианты. Здесь остаются последние четыре до перезапуска сервиса. В Директ ничего не отправляется.{cards}""".encode())
