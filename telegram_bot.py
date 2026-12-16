"""Configure the Mini App, and respond to pending commands during a scheduled run."""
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


def configure(url):
    if not re.fullmatch(r'https://[A-Za-z0-9.-]+(?:/[\w./-]*)?',url):
        raise ValueError('Invalid Pages URL')
    app = {'url':url.rstrip('/')+'/'}
    api('setChatMenuButton',menu_button={'type':'web_app','text':'Оценки','web_app':app})
    api('setMyDescription',description='Открой «Оценки» в меню. Выбери четверть и предмет, задай коэффициент и добавь оценки в прогноз. Не отправляй пароли или ключ в чат.')
    # The menu launches immediately. No perpetual polling, no grades in chats.
    updates=api('getUpdates',timeout=0,limit=50,allowed_updates=['message'])
    replied=set()
    for update in updates:
        msg=update.get('message',{})
        chat=msg.get('chat',{})
        if chat.get('type')!='private' or chat.get('id') in replied:
            continue
        if msg.get('text','').split('@')[0].split(' ')[0] not in ('/start','/grades','/help'):
            continue
        try:
            api('sendMessage',chat_id=chat['id'],text='Калькулятор доступен в меню «Оценки». Вводи ключ только в своём мини-приложении.',
                reply_markup={'inline_keyboard':[[{'text':'Открыть оценки','web_app':app}]]})
        except Exception:
            continue
        replied.add(chat['id'])
    if updates:
        api('getUpdates',offset=updates[-1]['update_id']+1,timeout=0,limit=1)


if __name__=='__main__':
    if not os.getenv('BOT_TOKEN'):
        print('Страница доступна. Для меню Telegram добавь BOT_TOKEN.')
    else:
        try:
            configure(os.environ['PAGE_URL'])
        except Exception:
            raise SystemExit('Telegram не подтвердил настройку. Проверь BOT_TOKEN, URL Pages и отсутствие другого обработчика бота.') from None
