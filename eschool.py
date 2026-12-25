"""Read the signed-in student's grades over HTTPS. Never log response bodies."""
import hashlib
import json
import os
import re
import secrets
import time
from datetime import datetime, timezone
from urllib.parse import quote, urlsplit
from zoneinfo import ZoneInfo

import httpx

API = 'https://app.eschool.center/ec-server/'
MSK = ZoneInfo('Europe/Moscow')


class JournalError(Exception):
    """Only fixed messages, step names and status codes may appear in public CI."""


class ConnectionFailure(JournalError):
    """Network interruption only. API rejections never activate the fallback."""


def proxy_url(raw):
    if not raw:
        return None
    try:
        if '://' not in raw:
            host, port, user, password = raw.split(':', 3)
            if not re.fullmatch(r'[\w.-]+', host) or not port.isdecimal():
                raise ValueError
            raw = f"http://{quote(user, safe='')}:{quote(password, safe='')}@{host}:{port}"
        url = urlsplit(raw)
        if (url.scheme not in ('http', 'https') or not url.hostname or not url.port
                or url.path not in ('', '/') or url.query or url.fragment
                or any(c.isspace() or ord(c) < 32 for c in raw)
                or (url.username is not None and not (url.username and url.password))):
            raise ValueError
        return raw
    except ValueError:
        raise JournalError('Проверь формат ESCHOOL_PROXY.') from None


def request(client, path, *, form=None, **params):
    # Repeat idempotent reads only. A connect timeout precedes sending the form.
    for attempt in range(3):
        try:
            if form is not None:
                response = client.post(path, data=form)
            else:
                response = client.get(path, params=params)
            if (form is not None or attempt == 2 or response.status_code not in (502, 503, 504)
                    or any(word in response.text[:16000].lower()
                           for word in ('captcha', 'challenge', 'проверка браузера', 'ddos-guard'))):
                break
        except httpx.ProxyError:
            raise JournalError('Не удалось подключиться через ESCHOOL_PROXY.') from None
        except (httpx.TimeoutException, httpx.ReadError, httpx.RemoteProtocolError) as err:
            if attempt == 2 or (form is not None and not isinstance(err, httpx.ConnectTimeout)):
                if form is None or isinstance(err, httpx.ConnectTimeout):
                    raise ConnectionFailure(f'eSchool {path} — соединение прервано.') from None
                raise JournalError('Вход не подтверждён из-за сетевой ошибки.') from None
        except httpx.HTTPError:
            raise JournalError(f'eSchool {path} — ошибка соединения.') from None
        print(f'Повтор запроса eSchool {path} после временного сбоя.', flush=True)
        time.sleep(2 ** (attempt + 1))
    status = response.status_code
    if status == 409 or (path == 'login' and response.content.strip() == b'3'):
        raise JournalError('eSchool требует подтверждения входа. Автоматический вход остановлен.')
    if status != 200:
        # Report only a fixed classification, never cookies, URLs, content or headers.
        body = response.text[:16000].lower()
        kind = 'другой ответ'
        if any(s in body for s in ('captcha', 'challenge-platform', 'checking your browser',
                                   'проверка браузера', 'verify you are human', 'ddos-guard')):
            kind = 'требуется проверка на сайте'
        elif 'json' in response.headers.get('content-type', ''):
            kind = 'ответ API'
        elif 'maintenance' in body or 'технические работы' in body:
            kind = 'технические работы'
        elif 'no server is available' in body or 'no healthy upstream' in body:
            kind = 'сервер приложения недоступен'
        elif '<html' in body:
            kind = 'страница HTML'
        raise JournalError(f'eSchool {path} — HTTP {status} ({kind}).')
    if path == 'login':
        if response.content.strip() in (b'1', b'4'):
            raise JournalError('eSchool отклонил вход. Проверь доступ к аккаунту.')
        return
    try:
        return response.json()
    except ValueError:
        raise JournalError(f'eSchool {path} — ожидался JSON.') from None


def authenticate(client, login, password):
    device = dict(cliType='web', cliVer='v.4441', deviceName='eschool-ball',
                  deviceModel='GitHub Actions', cliOs='Linux', cliOsVer=None,
                  deviceId=secrets.token_hex(16), pushToken=secrets.token_hex(32))
    request(client, 'login', form=dict(username=login, device=json.dumps(device),
                                      password=hashlib.sha256(password.encode()).hexdigest()))
    state = request(client, 'state', menu='false')
    if not isinstance(state, dict) or state.get('authenticated') in (False, 0, 'false'):
        raise JournalError('eSchool не подтвердил вход.')
    user = state.get('user') or {}
    pos = user.get('currentPosition') or {}
    uid = state.get('userId') or user.get('userId') or user.get('id') or pos.get('userId')
    if not uid or not str(uid).isdigit():
        raise JournalError('В профиле eSchool нет ID пользователя.')
    client.profile = user
    return str(uid)


def rows(data, step):
    if isinstance(data, dict):
        data = data.get('result', data.get('items'))
    if not isinstance(data, list) or not all(isinstance(x, dict) for x in data):
        raise JournalError(f'Изменился формат ответа eSchool ({step}).')
    return data


def date_time(value):
    s = str(value).strip()
    if s.isdigit():
        stamp = int(s)
        return datetime.fromtimestamp(stamp / 1000 if stamp >= 10**11 else stamp, MSK)
    if re.match(r'^\d{1,2}\.\d{1,2}\.\d{4}', s):
        dt = datetime.strptime(s.split()[0], '%d.%m.%Y')
    else:
        dt = datetime.fromisoformat(s)
    return dt.astimezone(MSK) if dt.tzinfo else dt.replace(tzinfo=MSK)


def start_year(item):
    for key in ('startDate', 'begDate', 'date1', 'begDateStr', 'year1'):
        value = item.get(key)
        if not value:
            continue
        if re.fullmatch(r'20\d\d', str(value)):
            return int(value)
        try:
            return date_time(value).year
        except (ValueError, OSError, OverflowError):
            continue
    for key in ('name', 'yearName', 'academYearName'):
        match = re.search(r'(20\d\d)\D+20\d\d', str(item.get(key)))
        if match:
            return int(match[1])


def current_group(years, classes, now):
    start = now.year if now.month >= 9 else now.year - 1
    year_ids = {str(y.get('yearId') or y.get('id')) for y in years
                if start_year(y) == start and (y.get('yearId') or y.get('id'))}
    groups = set()
    for c in classes:
        matches = (str(c['yearId']) in year_ids if year_ids and c.get('yearId')
                   else start_year(c) == start)
        if matches and c.get('groupId'):
            groups.add(str(c['groupId']))
    if len(groups) != 1:
        raise JournalError('Не удалось однозначно определить класс текущего учебного года.')
    return groups.pop()


def quarter_id(periods, q):
    found = set()
    def visit(items):
        for item in rows(items, 'периоды'):
            label = ' '.join(str(item.get('name', '')).lower().split())
            if label == f'{q} четверть' and item.get('id'):
                found.add(str(item['id']))
            if item.get('items'):
                visit(item['items'])
    visit(periods)
    if len(found) != 1:
        raise JournalError('Не удалось однозначно определить выбранную четверть.')
    return found.pop()


def parse_marks(value):
    text = re.sub(r'\s+', '', str(value))
    if not re.search(r'\d', text):
        return []
    if not re.fullmatch(r'[1-5](?:/[1-5])*', text):
        raise JournalError('Неизвестный формат оценки eSchool.')
    return [int(x) for x in text.split('/')]


def number(value):
    s = str(value).strip().replace(',', '.')
    if re.fullmatch(r'\d+(?:\.\d+)?', s):
        return float(s)


def read_period(q, units, lessons):
    subjects = {}
    for unit in rows(units, 'предметы'):
        name = unit.get('unitName')
        if not unit.get('unitId') or not isinstance(name, str) or not name.strip():
            raise JournalError('Не удалось распознать предмет eSchool.')
        subject = dict(name=name.strip(), unit=str(unit['unitId']), marks=[])
        average = number(unit.get('overMark', unit.get('average')))
        if average is not None and 1 <= average <= 5:
            subject['reported'] = average
        subjects[str(unit['unitId'])] = subject

    def add(lesson, part, mark):
        if 'markValue' not in mark and 'markVal' not in mark:
            raise JournalError('В ответе eSchool нет поля оценки.')
        values = parse_marks(mark.get('markValue', mark.get('markVal')))
        if not values:
            return
        weight = number(part.get('mrkWt', part.get('mktWt')))
        if not weight or weight > 1000:
            raise JournalError('Отсутствует или не распознан вес работы eSchool.')
        key = str(lesson.get('unitId') or '')
        if key not in subjects:
            name = lesson.get('subject')
            if not key or not isinstance(name, str) or not name.strip():
                raise JournalError('Не удалось сопоставить оценку с предметом.')
            subjects[key] = dict(name=name.strip(), unit=key, marks=[])
        try:
            dt = date_time(lesson.get('startDt') or mark.get('markDt') or mark.get('markDate'))
        except (ValueError, OSError, OverflowError):
            raise JournalError('Не распознана дата урока eSchool.') from None
        kind = str(part.get('lptName') or 'Работа')[:80]
        # Keep work identity independent of edits to the score or coefficient.
        part_id = part.get('lesPartId') or part.get('partId')
        work = json.dumps([lesson.get('lessonId') or dt.isoformat(), part_id or kind])
        for value in values:
            subjects[key]['marks'].append((dt, dict(date=dt.strftime('%d.%m'), kind=kind,
                                                   value=value, weight=weight, work=work)))

    for lesson in rows(lessons, 'уроки'):
        if 'markVal' in lesson and 'part' not in lesson:
            add(lesson, lesson, lesson)
            continue
        for part in rows(lesson.get('part') or [], 'работы'):
            for mark in rows(part.get('mark') or [], 'оценки'):
                add(lesson, part, mark)
    if not subjects:
        raise JournalError('eSchool вернул пустой список предметов.')
    for subject in subjects.values():
        marks = [m for _, m in sorted(subject['marks'], key=lambda x: x[0])]
        subject['marks'] = marks
        if 'reported' in subject:
            if not marks:
                raise JournalError('Есть средний балл, но нет оценок. Публикация остановлена.')
            calc = sum(m['value'] * m['weight'] for m in marks) / sum(m['weight'] for m in marks)
            if abs(calc - subject['reported']) > .010001:
                subject['mismatch'] = True
    return dict(label=f'{q} четверть', subjects=list(subjects.values()))


def sync(client, login, password, quarters, now):
    uid = authenticate(client, login, password)
    print('Вход в API eSchool подтверждён.', flush=True)
    years = rows(request(client, 'yearplan/academyears'), 'учебные годы')
    classes = rows(request(client, 'usr/getClassByUser', userId=uid), 'классы')
    group = current_group(years, classes, now)
    schedule = request(client, 'dict/periods/0', groupId=group)
    periods = []
    for q in sorted(set(quarters)):
        params = dict(userId=uid, eiId=quarter_id(schedule, q))
        units = request(client, 'student/getDiaryUnits/', **params)
        lessons = request(client, 'student/getDiaryPeriod_', **params)
        period = read_period(q, units, lessons)
        period['term'] = params['eiId']
        periods.append(period)
        print('Данные за четверть проверены.', flush=True)
    if not any(s['marks'] for p in periods for s in p['subjects']):
        raise JournalError('Нет распознанных оценок. Предыдущая выгрузка сохранена.')
    return dict(periods=periods, schedule=schedule_days(client, now), updated=now.astimezone(timezone.utc).isoformat(),
                source=hashlib.sha256(('ball-student:' + uid).encode()).hexdigest())


def schedule_days(client, now):
    """Уроки на две недели вперёд. Ошибка здесь не должна ломать оценки."""
    try:
        user = getattr(client, 'profile', {})
        if not user.get('prsId'):
            return None
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        d1 = int(start.timestamp() * 1000)
        data = request(client, 'student/getPrsDiary', prsId=user['prsId'],
                       d1=d1, d2=d1 + 14 * 86400000 - 1)
        try:
            rings = rows(request(client, 'dict/ringsUsing', yearId=user['orgYearId']), 'звонки')
        except JournalError:
            rings = []
        rings = {str(s.get('id')): s.get('rings') or [] for s in rings}
        result = []
        for lesson in data.get('lesson') or []:
            item = dict(date=date_time(lesson['date']).strftime('%Y-%m-%d'),
                        n=lesson.get('numInDay') or 0,
                        name=str((lesson.get('unit') or {}).get('name') or lesson.get('subject') or 'Урок')[:60],
                        room=str(lesson.get('classroomShortName') or lesson.get('classroomName') or '')[:40])
            for ring in rings.get(str(lesson.get('rngId')), []):
                if str(ring.get('num')) == str(item['n']) and ring.get('date1') is not None:
                    # Время звонка: берём только часы и минуты по Москве.
                    item['time'] = datetime.fromtimestamp(ring['date1'] / 1000, MSK).strftime('%H:%M')
            result.append(item)
        return sorted(result, key=lambda x: (x['date'], x['n']))
    except Exception:
        print('Расписание не загружено.', flush=True)
        return None


def collect(login, password, quarters):
    if not quarters or not all(q in (1, 2, 3, 4) for q in quarters):
        raise JournalError('Укажи четверти от 1 до 4.')
    proxy = proxy_url(os.environ.pop('ESCHOOL_PROXY', ''))
    backup = os.environ.pop('ESCHOOL_BACKUP', '') if not proxy else ''
    try:
        return collect_once(login, password, quarters, proxy)
    except ConnectionFailure:
        if not backup:
            raise
        print('Сетевой сбой. Повторяю синхронизацию через резервное подключение eSchool.', flush=True)
        return collect_once(login, password, quarters, proxy_url(backup))


def collect_once(login, password, quarters, proxy):
    print('API eSchool через прокси.' if proxy else 'Прямое подключение к API eSchool.', flush=True)
    try:
        with httpx.Client(base_url=API, proxy=proxy, timeout=httpx.Timeout(18, connect=10), trust_env=False,
                          follow_redirects=False, cookies={'site_ver': 'app'},
                          headers={'User-Agent': 'eschool-ball/1.0',
                                   'Accept': 'application/json, text/plain, */*',
                                   'Origin': 'https://app.eschool.center',
                                   'Referer': 'https://app.eschool.center/'}) as client:
            return sync(client, login, password, quarters, datetime.now(MSK))
    except JournalError:
        raise
    except Exception:
        raise JournalError('Ошибка клиента eSchool. Проверь настройки и формат API.') from None
