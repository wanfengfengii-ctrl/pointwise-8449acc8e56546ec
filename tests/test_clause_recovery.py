import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from tests.support import ServiceTest
from wire import ApiError, post


def outcome(send):
    try:
        return send()
    except ApiError as error:
        return error.status, {"error": error.code}


class ClauseRecoveryTests(ServiceTest):
    def _edit_call(self, session, question, answer):
        return post(self.desks.host_url, '/answer-edit', {
            'session_id': session, 'question_id': question['question_id'], 'request_id': 'e',
            'draft_id': answer['draft_id'], 'index': 0, 'delete_count': 0, 'insert': ['新']},
            with_status=True)

    def test_edit_reservation_idempotent_and_recovers(self):
        session = self.open()['session']['session_id']
        question = self.ask(session, 'q', '怎么签到')['question']
        answer = self.h('/answer', session_id=session, question_id=question['question_id'],
                        request_id='a', turn=1, clauses=['入口', '请签到'])
        with patch.object(self.desks.host, 'peer', ''):
            status, _ = outcome(lambda: self._edit_call(session, question, answer))
        self.assertEqual(status, 202)
        edited = self._edit_call(session, question, answer)
        self.assertEqual(edited[0], 200)
        self.assertTrue(edited[1]['draft_id'].endswith('D2'))
        # idempotent replay returns identical receipt
        self.assertEqual(self._edit_call(session, question, answer), edited)

    def test_race_resolves_one_winner_after_reopen(self):
        session = self.open()['session']['session_id']
        question = self.ask(session, 'q', '怎么签到')['question']
        answer = self.h('/answer', session_id=session, question_id=question['question_id'],
                        request_id='a', turn=1, clauses=['入口', '请签到'])
        r1 = self.t('/review-clause', session_id=session, question_id=question['question_id'],
                    request_id='r1', draft_id=answer['draft_id'], index=0, translation='Lobby')
        r2 = self.t('/review-clause', session_id=session, question_id=question['question_id'],
                    request_id='r2', draft_id=answer['draft_id'], index=1, translation='Sign in')
        edit = lambda: outcome(lambda: self._edit_call(session, question, answer))
        publish = lambda: outcome(lambda: post(self.desks.translation_url, '/publish', {
            'session_id': session, 'question_id': question['question_id'], 'request_id': 'p',
            'review_ids': [r1['review_id'], r2['review_id']]}, with_status=True))
        with patch.object(self.desks.host, 'peer', ''), patch.object(self.desks.translation, 'peer', ''):
            with ThreadPoolExecutor(max_workers=2) as workers:
                interrupted = [workers.submit(edit).result(), workers.submit(publish).result()]
        self.assertIn(202, [item[0] for item in interrupted])
        self.desks.reopen()
        with ThreadPoolExecutor(max_workers=2) as workers:
            edit_r = workers.submit(edit).result()
            pub_r = workers.submit(publish).result()
        self.assertEqual({edit_r[0], pub_r[0]}, {200, 409})


if __name__ == '__main__':
    unittest.main()
