"""Build the exact Pages allowlist. No login or plaintext data goes to disk."""
import base64
import json
import os
from pathlib import Path
import re
import secrets
from shutil import copyfile
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from eschool import collect, JournalError


def seal(data, key):
    if not re.fullmatch('[a-fA-F0-9]{64}', key):
        raise JournalError('Нужен случайный GRADES_KEY, 64 шестнадцатеричных символа.')
    iv = secrets.token_bytes(12)
    plain = json.dumps(data, ensure_ascii=False, separators=(',', ':')).encode()
    return base64.b64encode(iv + AESGCM(bytes.fromhex(key)).encrypt(iv, plain, b'ball-v1'))


def publish(folder, payload=None):
    folder.mkdir(exist_ok=False)
    for name in ('style.css','app.js','math.js','demo.js','key.html'):
        copyfile(Path('web')/name, folder/name)
    html = Path('web/index.html').read_text(encoding='utf-8')
    if payload is not None:
        html = html.replace('<html lang="ru">','<html lang="ru" data-journal="live">')
        (folder/'journal.enc').write_bytes(payload)
    # No third-party JS in the view where the encryption key is entered.
    policy = """<meta http-equiv="Content-Security-Policy" content="default-src 'self'; connect-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; form-action 'none'; base-uri 'none'">"""
    (folder/'index.html').write_text(html.replace('<!-- TELEGRAM -->',policy),encoding='utf-8')


def main():
    login,password,key = [os.environ.pop(x,'') for x in ('ESCHOOL_LOGIN','ESCHOOL_PASSWORD','GRADES_KEY')]
    if not any((login,password,key)):
        if os.getenv('GITHUB_EVENT_NAME') == 'schedule':
            raise JournalError('Синхронизация не настроена.')
        publish(Path('_site'))
        print('Демо собрано. Для подключения дневника добавь все три секрета.')
        return
    if not all((login,password,key)):
        raise JournalError('Заполни ESCHOOL_LOGIN, ESCHOOL_PASSWORD и GRADES_KEY.')
    seal({},key)
    q = os.getenv('QUARTERS','').strip() or '2'
    if not re.fullmatch(r'[1-4](?:\s*,\s*[1-4])*',q):
        raise JournalError('Пример значения QUARTERS — 1,2')
    data = collect(login,password,[int(x) for x in q.split(',')])
    publish(Path('_site'),seal(data,key))
    print('Выгрузка проверена и зашифрована.')


if __name__ == '__main__':
    try:
        main()
    except JournalError as exc:
        raise SystemExit(str(exc)) from None
    except Exception:
        raise SystemExit('Сборка остановлена. Проверь доступность eSchool, браузер и разметку карточек. Подробности скрыты для защиты данных.') from None
