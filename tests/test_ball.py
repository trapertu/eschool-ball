import tempfile
import unittest
from unittest.mock import patch
import httpx
import os
import eschool
import json
import hashlib
from datetime import datetime
from urllib.parse import parse_qs
from pathlib import Path
from build import publish, seal
from eschool import parse_marks, read_period, JournalError, sync, API, MSK, proxy_url
import telegram_bot

class BallTests(unittest.TestCase):
    def test_cells(self):
        self.assertEqual(parse_marks("4 / 3/ 2"),[4,3,2])
        for item in ["б",".","н","у"," "]:
            self.assertEqual(parse_marks(item),[])
        with self.assertRaises(JournalError):
            parse_marks("5/6")

    def test_build(self):
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'out'
            publish(out,seal({'name':'test-grade-secret'},'aa'*32))
            self.assertEqual(len(list(out.iterdir())),7)
            for path in out.iterdir():
                self.assertNotIn(b'test-grade-secret',path.read_bytes())
            self.assertIn('data-journal="live"',(out/'index.html').read_text())

    def test_telegram(self):
        with patch.object(telegram_bot,'api') as api:
            telegram_bot.set_menu('https://example.org/ball/')
            self.assertEqual(api.call_args_list[0].kwargs['menu_button']['web_app']['url'],'https://example.org/ball/')
            self.assertEqual(api.call_count, 2)


NOW = datetime(2026, 12, 16, tzinfo=MSK)


def lesson(value='5', weight='1,75', date='2026-11-17T22:00:00Z'):
    return {'unitId': 12, 'startDt': date, 'teacherFio': 'private',
            'part': [{'lptName': 'Тест', 'mrkWt': weight,
                      'mark': [{'markNum': 1, 'markValue': value}]}]}


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.routes = {
            'login': httpx.Response(200, headers={'Set-Cookie':'JSESSIONID=fake; Path=/ec-server; Secure'}),
            'state': {'authenticated': True, 'user': {'userId': 123, 'email': 'private'}},
            'yearplan/academyears': [{'yearId': 20, 'begDate': '2026-09-01'}],
            'usr/getClassByUser': [{'yearId': 19, 'groupId': 1}, {'yearId': 20, 'groupId': 2}],
            'dict/periods/0': {'items': [{'name': '1 полугодие', 'id': 42, 'items': [
                {'name': '2 четверть', 'id': 94}, {'name': '1 четверть', 'id': 84}]}]},
            'student/getDiaryUnits/': {'result': [{'unitId': 12, 'unitName': 'История', 'overMark': '4,50'},
                                                 {'unitId': 11, 'unitName': 'Химия'}]},
            'student/getDiaryPeriod_': {'result': [lesson(), lesson('4', date='10.11.2026'), lesson('н', None)]},
        }
        self.calls = []

    def respond(self, req):
        self.assertTrue(str(req.url).startswith(API))
        path = req.url.path.removeprefix('/ec-server/')
        self.calls.append(path)
        if path == 'login':
            self.assertEqual(req.method, 'POST')
            body = parse_qs(req.content.decode())
            self.assertEqual(body['password'], [hashlib.sha256(b'pass').hexdigest()])
            self.assertEqual(body['username'], ['student'])
        else:
            self.assertEqual(req.method, 'GET')
            self.assertIn('JSESSIONID=fake', req.headers['Cookie'])
        if path == 'dict/periods/0':
            self.assertEqual(req.url.params['groupId'], '2')
        if path.startswith('student/'):
            self.assertEqual(req.url.params['userId'], '123')
            self.assertIn(req.url.params['eiId'], ['94', '84'])
        data = self.routes[path]
        return data if isinstance(data, httpx.Response) else httpx.Response(200, json=data)

    def run_sync(self, quarters=(2,)):
        with httpx.Client(base_url=API, transport=httpx.MockTransport(self.respond)) as client:
            return sync(client, 'student', 'pass', quarters, NOW)

    def test_sync(self):
        result = self.run_sync([2, 1, 2])
        self.assertNotIn('private', json.dumps(result))
        self.assertEqual([p['label'] for p in result['periods']], ['1 четверть', '2 четверть'])
        self.assertEqual(len(self.calls), 9)
        s, empty = result['periods'][1]['subjects']
        self.assertEqual(s['reported'], 4.5)
        self.assertNotIn('mismatch', s)
        self.assertEqual([m['date'] for m in s['marks']], ['10.11', '18.11'])
        self.assertEqual([m['value'] for m in s['marks']], [4, 5])
        self.assertEqual(s['marks'][1]['weight'], 1.75)
        self.assertFalse(empty['marks'])

    def test_multiple_marks(self):
        row = lesson()
        row['part'][0]['mark'].append({'markValue': '4', 'markNum': 2})
        subjects = read_period(2, [{'unitId': 12, 'unitName': 'Тест', 'overMark': 4}], [row])['subjects']
        self.assertTrue(subjects[0]['mismatch'])
        self.assertEqual([(m['value'], m['weight']) for m in subjects[0]['marks']], [(5, 1.75), (4, 1.75)])

    def test_invalid_weight(self):
        for weight in [None, 0, '???', -1]:
            with self.assertRaises(JournalError):
                read_period(2, [], [lesson('5', weight)])

    def test_no_half_year_fallback(self):
        self.routes['dict/periods/0']['items'][0].pop('items')
        with self.assertRaises(JournalError):
            self.run_sync()

    def test_no_partial_data(self):
        for broken in [{'result': []}, {'result': [{}]}, {'renamed': []}]:
            self.routes['student/getDiaryPeriod_'] = broken
            with self.assertRaises(JournalError):
                self.run_sync()

    def test_no_replay_redirect_or_leaks(self):
        for code in (302, 401, 403, 409, 429, 503):
            self.calls.clear()
            self.routes['login'] = httpx.Response(code, text='private', headers={'Location':'https://example.org/'})
            with self.assertRaises(JournalError) as err:
                self.run_sync()
            self.assertNotIn('private', str(err.exception))
            self.assertEqual(self.calls, ['login'])

    def test_proxy(self):
        self.assertIsNone(proxy_url(''))
        self.assertEqual(proxy_url('example.org:8080:user:p@ss'), 'http://user:p%40ss@example.org:8080')
        with self.assertRaises(JournalError):
            proxy_url('bad')

    @patch('eschool.time.sleep')
    def test_retry_reads_without_relogin(self, sleep):
        original = self.respond
        responses = [httpx.ReadTimeout("private"), httpx.Response(502)]
        def unstable(req):
            if req.url.path.endswith('/state') and responses:
                item = responses.pop(0)
                if isinstance(item, Exception):
                    raise item
                return item
            return original(req)
        self.respond = unstable
        self.run_sync()
        self.assertEqual(self.calls.count('login'), 1)
        self.assertEqual(sleep.call_count, 2)

    @patch('eschool.time.sleep')
    def test_login_read_timeout_not_replayed(self, sleep):
        self.respond = unittest.mock.Mock(side_effect=httpx.ReadTimeout('private'))
        with self.assertRaises(JournalError) as e:
            self.run_sync()
        self.assertNotIn('private', str(e.exception))
        self.assertEqual(self.respond.call_count, 1)
        sleep.assert_not_called()

    @patch('eschool.collect_once')
    def test_backup_for_network_failure_only(self, once):
        env = {'ESCHOOL_BACKUP': 'http://example.org:8080', 'ESCHOOL_PROXY': ''}
        with patch.dict(os.environ, env):
            once.side_effect = [eschool.ConnectionFailure('network'), 'ok']
            self.assertEqual(eschool.collect('s', 'p', [2]), 'ok')
            self.assertEqual([x.args[-1] for x in once.call_args_list],[None, env['ESCHOOL_BACKUP']])
        once.reset_mock()
        with patch.dict(os.environ, env):
            once.side_effect = JournalError('denied')
            with self.assertRaises(JournalError):
                eschool.collect('s','p',[2])
            self.assertEqual(once.call_count, 1)
