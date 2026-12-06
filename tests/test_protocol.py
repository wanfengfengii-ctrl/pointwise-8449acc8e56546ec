from concurrent.futures import ThreadPoolExecutor
from tests.support import ServiceTest


class ProtocolTests(ServiceTest):
    def test_source_errors_do_not_open_a_followup(self):
        session = self.open()['session']['session_id']
        self.failure(404, 'unknown_session', self.h, '/next', session_id='missing')
        self.failure(400, 'invalid_question', self.ask, session, 'bad', '  ')
        first = self.ask(session, 'q1', '签到点在哪')['question']
        second = self.ask(session, 'q2', '资料几点发')['question']
        self.failure(409, 'no_accepted_clarification', self.answer, first, 'bad', '西厅', 2)
        original = self.answer(first, 'a1', '入口旁')['answer']
        notice = {'session_id': session, 'question_id': second['question_id'], 'text': '哪边',
                  'original_answer_id': original['answer_id'], 'clarification_id': second['question_id'] + '/C1'}
        self.failure(409, 'wrong_source', self.h, '/internal/clarifications', **notice)
        args = self.clarification_args(original)
        self.failure(409, 'wrong_source', self.t, '/clarification', **(args | {'question_id': second['question_id']}))
        self.failure(404, 'unknown_answer', self.t, '/clarification', **(args | {'answer_id': 'missing'}))
        self.assertEqual(self.h('/next', session_id=session)['item']['question_id'], second['question_id'])
        self.publish(original, 'p1', 'By the entrance')
        self.failure(409, 'already_published', self.t, '/clarification', **args)

    def test_competing_close_requests_share_frozen_booklet(self):
        session = self.open()['session']['session_id']
        question = self.ask(session, 'q', '签到')['question']
        publication = self.publish(self.answer(question, 'a', '西厅')['answer'], 'p', 'West hall')
        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(self.h, '/close', session_id=session, request_id='close-a')
            second = pool.submit(self.h, '/close', session_id=session, request_id='close-b')
            a, b = first.result(), second.result()
        self.assertEqual(a, b)
        self.assertEqual(a['status'], 'issued')
        self.assertIn(a['booklet']['receipt_id'], ('close:close-a', 'close:close-b'))
        self.assertEqual(a['booklet']['entries'], [publication])
        self.assertEqual(self.h('/booklet', request_id='close-a'), a)
        self.assertEqual(self.h('/booklet', request_id='close-b'), a)
