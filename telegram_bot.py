"""Telegram transport and Mini App menu. Never log the token or request data."""
import json
import os
import re
from urllib.request import Request, urlopen


def api(method, **params):
    endpoint = 'https://api.telegram.org/bot' + os.environ['BOT_TOKEN'] + '/' + method
    req = Request(endpoint, json.dumps(params).encode(), {'Content-Type':'application/json'})
    with urlopen(req, timeout=15) as response:
        obj=json.load(response)
    if not obj.get('ok'):
        raise RuntimeError('Telegram error')
    return obj['result']


def set_menu(url):
    if not re.fullmatch(r'https://[A-Za-z0-9.-]+(?:/[\w./-]*)?',url):
        raise ValueError('Invalid Pages URL')
    app = {'url':url.rstrip('/')+'/'}
    api('setChatMenuButton',menu_button={'type':'web_app','text':'Оценки','web_app':app})
    api('setMyDescription',description='Выбери предмет в меню «Оценки» и рассчитай средний балл. Личные уведомления доступны владельцу. Не отправляй ключ или пароль в чат.')
    return app


if __name__ == '__main__':
    if os.getenv('BOT_TOKEN'):
        try:
            set_menu(os.environ['PAGE_URL'])
        except Exception:
            raise SystemExit('Не удалось настроить меню Telegram.') from None
