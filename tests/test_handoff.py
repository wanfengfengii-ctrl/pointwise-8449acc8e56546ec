from tests.support import ServiceTest
from wire import encode


class HandoffTests(ServiceTest):
    def _hold_after_commit(self):
        session = self.open()['session']['session_id']
        question = self.ask(session, 'q1', '签到点在哪')['question']
        original = self.answer(question, 'a1', '入口旁')['answer']
        args = self.clarification_args(original)
        self.assertEqual(len(self.t('/ready', session_id=session)['items']), 1)
        self.desks.hold_clarification.set()
        self.desks.drop_response.set()
        self.failure(503, 'peer_unavailable', self.t, '/clarification', **args)
        self.assertFalse(self.desks.drop_response.is_set(), 'the successful response reached the drop point')
        self.assertEqual(self.h('/next', session_id=session), {'item': None})
        self.assertEqual(self.t('/ready', session_id=session), {'items': []})
        return session, question, original, args

    def _complete(self, session, question, original, args, resend_first):
        resend = {'session_id': session, 'question_id': question['question_id']}
        self.desks.reopen()
        self.desks.hold_clarification.clear()
        if resend_first:
            self.assertEqual(self.t('/delivery/clarification', **resend), {'status': 'delivered'},
                             'v6.restore_original_delivery')
        receipt = self.t('/clarification', **args)
        work = self.h('/next', session_id=session)['item']
        self.assertIsNotNone(work, 'v6.restore_original_delivery')
        self.assertEqual((work['question_id'], work['turn'], work['clarification']),
                         (question['question_id'], 2, '指东厅还是西厅'))
        self.assertEqual(self.t('/delivery/clarification', **resend), {'status': 'delivered'})
        self.assertEqual(self.h('/next', session_id=session)['item'], work)
        self.assertEqual(receipt['receipt_id'], 'clarification:c1')
        self.assertEqual(self.t('/clarification', **args), receipt)
        self.failure(409, 'request_conflict', self.t, '/clarification', **(args | {'text': '换正文'}))
        reply_receipt = self.answer(question, 'a2', '西厅入口旁', 2)
        reply = reply_receipt['answer']
        self.assertEqual(reply['answer_id'], work['answer_id'])
        self.assertEqual(reply['clarification_id'], receipt['clarification']['clarification_id'])
        self.assertEqual(self.answer(question, 'a2', '西厅入口旁', 2), reply_receipt)
        self.failure(409, 'already_answered', self.answer, question, 'a3', '重复续答', 2)
        self.assertEqual(self.h('/delivery/answer', session_id=session, answer_id=original['answer_id']),
                         {'status': 'delivered'})
        self.assertEqual(self.h('/next', session_id=session), {'item': None})
        self.assertEqual(self.h('/close', session_id=session, request_id='close1'),
                         {'status': 'pending', 'booklet': None}, 'v6.await_publication')
        self.assertEqual(self.h('/booklet', request_id='close1'), {'status': 'not_issued', 'booklet': None})
        publication = self.publish(reply, 'p1', 'By the west hall entrance')
        self.assertEqual(self.t('/delivery/clarification', **resend), {'status': 'delivered'})
        fixed = self.h('/close', session_id=session, request_id='close1')
        self.assertEqual(fixed['status'], 'issued')
        self.assertEqual(fixed['booklet']['receipt_id'], 'close:close1')
        self.assertEqual(fixed['booklet']['entries'], [publication])
        entry = fixed['booklet']['entries'][0]['entry']
        expected = {'original': '西厅入口旁', 'sources': [question['question_id'], original['answer_id'], reply['answer_id']]}
        actual = {'original': entry['original'], 'sources': [source['id'] for source in entry['sources']]}
        self.assertEqual(actual, expected)
        self.assertEqual(entry['translation'], 'By the west hall entrance')
        self.desks.reopen()
        recovered = self.h('/booklet', request_id='close1')
        self.assertEqual(recovered, fixed)
        self.assertEqual(self.h('/booklet', booklet_number=fixed['booklet']['booklet_number']), fixed)
        if resend_first:
            print('POINTWISE_SCENARIO ' + encode({
                'case_id': 'v6', 'input': {'question': question['question'], 'clarification': args['text'],
                                          'delivery_order': ['stored_delivery', 'request_replay']},
                'expected': expected, 'actual': actual,
                'downstream_expected': 'close:close1', 'downstream_actual': recovered['booklet']['receipt_id'],
                'code_paths': ['translation/clarifications.py', 'host/handoff.py', 'closing/issue.py'],
                'oracle': '唯一续答为西厅入口旁，原题、首答和续答依次入册，重开复领 close1 的首执。'
            }))

    def _incident(self, resend_first):
        session, question, original, args = self._hold_after_commit()
        self.assertEqual(self.h('/close', session_id=session, request_id='close1'),
                         {'status': 'pending', 'booklet': None}, 'v6.inflight_pending')
        self.assertEqual(self.h('/booklet', request_id='close1'), {'status': 'not_issued', 'booklet': None})
        self.failure(409, 'intake_closed', self.ask, session, 'q2', '新问题')
        self._complete(session, question, original, args, resend_first)

    def test_inflight_close_then_original_delivery_first(self):
        self._incident(resend_first=True)

    def test_inflight_close_then_request_replay_first(self):
        self._incident(resend_first=False)

    def test_recovery_independent_of_first_close(self):
        session, question, original, args = self._hold_after_commit()
        self._complete(session, question, original, args, resend_first=True)
