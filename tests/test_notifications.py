import hashlib
import unittest
from unittest.mock import patch
from cryptography.exceptions import InvalidTag
from notifications import additions, summary, process, checkpoint, decode, CONTEXT

APP = {'url': 'https://example.org/'}
PAIR = hashlib.sha256(b'synthetic').hexdigest()


def mark(value=5, weight=1.75, work='a'):
    return dict(value=value, weight=weight, work=work, date='15.12')


def journal(*marks, term='2', source='student'):
    return dict(updated='2026-12-16', source=source, periods=[
        dict(label='2 четверть', term=term, subjects=[
            dict(unit='8', name='История', marks=list(marks))])])


def command(cid=101, text='/notify synthetic', chat_type='private', date=10):
    return {'update_id': 34, 'message': {'text': text, 'date': date, 'from': {'id': cid},
                                        'chat': {'id': cid, 'type': chat_type}}}


class NotificationTests(unittest.TestCase):
    def run_bot(self, state, data, updates=(), digest=''):
        with patch('notifications.api') as api:
            api.return_value = updates
            result = process(state.copy(), data, APP, digest, now=20)
        return result, [c.kwargs for c in api.call_args_list if c.args[0]=='sendMessage']

    def test_pair_and_ignore_old_marks(self):
        state, msgs = self.run_bot({}, journal(mark()), [command()], PAIR)
        self.assertEqual(len(msgs), 1)
        self.assertIn('включены', msgs[0]['text'])
        self.assertNotIn('История', msgs[0]['text'])
        self.assertEqual(state['owner'], 101)
        self.assertEqual(state['offset'], 35)
        self.assertFalse(self.run_bot(state, journal(mark()))[1])

    def test_not_public(self):
        for cmd in [command(text='/start'), command(text='/notify wrong'),
                    command(chat_type='group'), command(date=-100000), command(text='/notify')]:
            state, msgs = self.run_bot({}, journal(mark()), [cmd], PAIR)
            self.assertFalse(state['owner'])
            self.assertFalse(any('История' in m['text'] for m in msgs))

    def test_single_owner_new_grade_and_no_duplicates(self):
        state, _ = self.run_bot({}, journal(mark(3, 1)), [command()], PAIR)
        data = journal(mark(3, 1), mark(), mark())
        state, msgs = self.run_bot(state, data, [command(202)], PAIR)
        self.assertEqual(len(msgs), 1)
        self.assertEqual(msgs[0]['chat_id'], 101)
        self.assertEqual(msgs[0]['text'].count('5 × 1,75'), 2)
        self.assertIn('3,00 → 4,56', msgs[0]['text'])
        self.assertTrue(msgs[0]['protect_content'])
        self.assertFalse(self.run_bot(state, data)[1])
        self.assertFalse(self.run_bot(state, journal(mark(), source='other'))[0]['owner'])

    def test_pause_resume(self):
        state, _ = self.run_bot({}, journal(mark()), [command()], PAIR)
        data = journal(mark(), mark())
        state, replies = self.run_bot(state, data, [command(text='/stop')])
        self.assertFalse(state['enabled'])
        self.assertNotIn('История', replies[0]['text'])
        self.assertFalse(self.run_bot(state, data)[1])
        state, replies = self.run_bot(state, journal(mark(), mark(), mark()), [command(text='/notify')])
        self.assertTrue(state['enabled'])
        self.assertEqual(len(replies), 1)
        self.assertNotIn('История', replies[0]['text'])

    def test_corrections_and_period(self):
        self.assertFalse(summary(journal(mark()), journal(mark(4))))
        self.assertFalse(summary(journal(mark()), journal(mark(weight=2))))
        self.assertFalse(summary(journal(mark()), journal(mark(), mark(), term='3')))
        self.assertFalse(summary(journal(mark(), mark()), journal(mark())))
        self.assertIn('История', summary(journal(), journal(mark())))
        self.assertEqual(list(additions([mark(4)], [mark(5), mark(4)])), [mark()])
        self.assertIn('История', summary(journal(mark()), journal(mark(work='b'))))

    def test_sealed_state(self):
        key = bytes(32)
        state = {'owner': 123456789, 'journal': journal(mark())}
        payload = checkpoint(state, key)
        self.assertNotIn(b'123456789', payload)
        self.assertEqual(decode(payload, key, CONTEXT), state)
        for k, ctx in [(b'b'*32, CONTEXT), (key, b'ball-v1')]:
            with self.assertRaises(InvalidTag):
                decode(payload, k, ctx)

    @patch('builtins.print',new=lambda *a, **k: None)
    @patch('notifications.api')
    def test_delivery_check(self, api):
        api.return_value = []
        data = journal(mark())
        state = dict(source='student', journal=data, enabled=True, owner=101)
        process(state.copy(), data, APP, test=True)
        self.assertEqual(api.call_args.kwargs['chat_id'], 101)
        self.assertIn('Проверка прошла', api.call_args.kwargs['text'])
        api.reset_mock()
        process(state.copy(), journal(mark(),mark()), APP, test=True)
        self.assertEqual(api.call_count, 2)
        self.assertIn('Новые оценки', api.call_args.kwargs['text'])
        for muted in [{}, dict(state, enabled=False)]:
            api.reset_mock()
            process(muted, data, APP, test=True)
            self.assertEqual(api.call_count, 1)
