"""Private, single-recipient notifications for a successfully deployed journal."""
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from collections import defaultdict, Counter
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from telegram_bot import api, set_menu

STATE = Path('ball-notify.enc')
CONTEXT = b'ball-telegram-checkpoint-v1'


def decode(blob, key, context):
    raw = base64.b64decode(blob.strip(), validate=True)
    return json.loads(AESGCM(key).decrypt(raw[:12], raw[12:], context))


def checkpoint(state, key):
    iv = secrets.token_bytes(12)
    raw = json.dumps(state, ensure_ascii=False, separators=(',', ':')).encode()
    return base64.b64encode(iv + AESGCM(key).encrypt(iv, raw, CONTEXT))


def average(subject):
    marks = subject.get('marks', [])
    if not marks:
        return '—'
    if 'reported' in subject:
        result = Decimal(str(subject['reported']))
    else:
        weights = [Decimal(str(m['weight'])) for m in marks]
        result = sum(m['value'] * w for m, w in zip(marks, weights)) / sum(weights)
    return str(result.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)).replace('.', ',')


def additions(before, after):
    """Match unchanged values first, then treat replacements as corrections."""
    previous = defaultdict(Counter)
    current = defaultdict(list)
    for mark in before:
        previous[mark['work']][mark['value']] += 1
    for mark in after:
        current[mark['work']].append(mark)
    for work, marks in current.items():
        count = previous[work]
        extra = []
        for mark in marks:
            if count[mark['value']]:
                count[mark['value']] -= 1
            else:
                extra.append(mark)
        yield from extra[sum(count.values()):]


def summary(old, new):
    # The first snapshot of each academic period is a silent baseline.
    previous = {p['term']: p for p in old['periods']}
    lines = []
    for period in new['periods']:
        prior = previous.get(period['term'])
        if prior is None:
            continue
        subjects = {s['unit']: s for s in prior['subjects']}
        for subject in period['subjects']:
            before = subjects.get(subject['unit'], {})
            fresh = list(additions(before.get('marks', []), subject['marks']))
            if not fresh:
                continue
            name = ' '.join(subject['name'].split())[:100]
            heading = name + (' · ' + period['label'] if len(new['periods']) > 1 else '')
            lines.append(heading)
            for m in fresh:
                weight = format(m['weight'], 'g').replace('.', ',')
                lines.append(f"{m['value']} × {weight}  ·  {m['date']}")
            lines.append(f"Средний балл  {average(before)} → {average(subject)}")
            lines.append('')
    if not lines:
        return ''
    text = '📚 Новые оценки\n\n' + '\n'.join(lines).rstrip()
    if len(text) > 3500:
        text = text[:3450].rsplit('\n', 1)[0] + '\n… Остальные оценки смотри в журнале.'
    return text


def send(chat, text, app):
    api('sendMessage', chat_id=chat, text=text, protect_content=True,
        link_preview_options={'is_disabled': True},
        reply_markup={'inline_keyboard': [[{'text': 'Открыть оценки', 'web_app': app}]]})


def process(state, journal, app, pair_hash='', now=None, *, test=False):
    """Authorize only the private sender of a matching one-time command."""
    now = int(time.time()) if now is None else now
    if state.get('source') != journal['source']:
        state = {'source': journal['source']}
    old = state.get('journal')
    if old and journal['updated'] < old['updated']:
        raise ValueError('Stale snapshot')
    # Acknowledge only updates committed by a previous successful run.
    offset = state['offset'] if state.get('offset') and now-state['seen'] < 86400 else None
    opts = {'offset': offset} if offset is not None else {}
    updates = api('getUpdates', timeout=0, limit=100, allowed_updates=['message'], **opts)
    owner = state.get('owner')
    enabled = state.get('enabled', False)
    fresh_start = False
    replies = {}
    for update in updates:
        msg = update.get('message', {})
        chat = msg.get('chat', {})
        sender = msg.get('from', {})
        cid = chat.get('id')
        if (chat.get('type') != 'private' or not isinstance(cid, int) or cid <= 0
                or cid != sender.get('id') or sender.get('is_bot') or msg.get('forward_origin')):
            continue
        parts = msg.get('text', '').strip().split()
        if not parts:
            continue
        cmd = parts[0].split('@')[0].lower()
        if cmd in ('/start', '/grades', '/help'):
            replies.setdefault(cid, 'Открой оценки кнопкой ниже. Для привязанного чата /stop ставит уведомления на паузу, /notify включает их снова. Не отправляй сюда пароль или ключ.')
        if cmd == '/notify' and len(parts) == 2 and not owner:
            if (re.fullmatch('[0-9a-f]{64}', pair_hash)
                    and 0 <= now-msg.get('date', 0) <= 86400
                    and hmac.compare_digest(hashlib.sha256(parts[1].encode()).hexdigest(), pair_hash)):
                owner = cid
        if cid != owner:
            continue
        if cmd == '/stop':
            enabled = False
            replies[cid] = 'Уведомления выключены. Чтобы снова получать их, отправь /notify.'
        elif cmd == '/notify':
            fresh_start = fresh_start or not enabled
            enabled = True
            replies[cid] = ('🔔 Уведомления включены. Пришлю новые оценки, их вес и изменение среднего балла. '
                            'Проверяю журнал каждые полчаса с 08:00 до 20:00 по Москве, пн–сб. Отключить — /stop.')
    if updates:
        state.update(offset=updates[-1]['update_id']+1, seen=now)
    for cid, text in replies.items():
        if cid == owner:
            send(cid, text, app)
        else:
            try:
                send(cid, text, app)
            except Exception:
                pass
    if owner and enabled and old and not fresh_start:
        text = summary(old, journal)
        if text:
            send(owner, text, app)
            if test:
                print('Telegram принял уведомление.')
        elif test:
            send(owner, '🔔 Проверка прошла. Журнал обновлён, уведомления подключены. Новых оценок с прошлой проверки нет.', app)
            print('Telegram принял тестовое сообщение.')
    elif test and not (owner and enabled):
        print('Нет активной подписки. Проверь привязку и команду /notify.')
    state.update(owner=owner, enabled=enabled, journal=journal)
    return state


def main():
    token = os.environ.get('BOT_TOKEN')
    if not token:
        return
    journal_file = Path('journal.enc')
    if not journal_file.exists():
        set_menu(os.environ['PAGE_URL'])
        return
    grade_key = bytes.fromhex(os.environ['GRADES_KEY'])
    journal = decode(journal_file.read_bytes(), grade_key, b'ball-v1')
    key = hmac.digest(grade_key, CONTEXT + token.encode(), 'sha256')
    try:
        state = decode(STATE.read_bytes(), key, CONTEXT) if STATE.exists() else {}
    except InvalidTag:
        # A changed key or bot must never inherit the old binding.
        state = {}
        print('Состояние уведомлений не подтверждено. Нужна повторная привязка.')
    if os.getenv('UPDATE_MENU') == 'true':
        app = set_menu(os.environ['PAGE_URL'])
    else:
        app = {'url': os.environ['PAGE_URL'].rstrip('/')+'/'}
    pair_hash = os.getenv('PAIR_SHA256', '').strip()
    was_bound = bool(state.get('owner'))
    state = process(state, journal, app, pair_hash, test=os.getenv('NOTIFY_TEST') == 'true')
    STATE.write_bytes(checkpoint(state, key))
    if pair_hash:
        if was_bound:
            print('Чат уже привязан.')
        else:
            print('Привязка подтверждена Telegram.' if state.get('owner') else 'Команда привязки не найдена.')
    if not state.get('owner'):
        print('Привязка Telegram отсутствует.')
    elif not state.get('enabled'):
        print('Уведомления приостановлены.')
    else:
        print('Подписка Telegram активна.')
    print('Проверка уведомлений завершена.')


if __name__ == '__main__':
    try:
        main()
    except Exception:
        raise SystemExit('Не удалось проверить уведомления. Данные скрыты. Проверь Telegram и состояние синхронизации.') from None
