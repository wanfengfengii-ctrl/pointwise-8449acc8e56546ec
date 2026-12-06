from tests.support import ServiceTest


class ClarificationTests(ServiceTest):
    def test_one_clarification_selects_reply_and_preserves_sources(self):
        session = self.open()['session']['session_id']
        question = self.ask(session, 'q1', '签到点在哪')['question']
        other = self.ask(session, 'q2', '资料几点发')['question']
        original = self.answer(question, 'a1', '入口旁')['answer']
        second = self.answer(other, 'a2', '四点发')['answer']
        prior = self.publish(second, 'p2', 'Handouts at four')
        reader = {'session_id': session, 'reader_id': 'guest'}
        self.h('/feed', **reader, confirm=prior['publication_id'])
        args = self.clarification_args(original)
        clarification = self.t('/clarification', **args)
        self.assertEqual(self.t('/clarification', **args), clarification)
        self.failure(409, 'already_clarified', self.t, '/clarification', **(args | {'request_id': 'c2'}))
        work = self.h('/next', session_id=session)['item']
        self.assertEqual((work['accepted_seq'], work['question_id'], work['turn'], work['clarification']),
                         (1, question['question_id'], 2, '指东厅还是西厅'))
        reply = self.answer(question, 'a3', '西厅入口旁', 2)['answer']
        self.assertEqual(reply['clarification_id'], clarification['clarification']['clarification_id'])
        public = self.publish(reply, 'p1', 'By the west hall entrance')
        self.assertEqual(public['publish_seq'], 2)
        self.assertEqual(public['entry']['original'], '西厅入口旁')
        self.assertEqual(public['entry']['translation'], 'By the west hall entrance')
        self.assertEqual(public['entry']['sources'], [
            {'kind': 'question', 'id': question['question_id']},
            {'kind': 'answer', 'id': original['answer_id']},
            {'kind': 'reply', 'id': reply['answer_id']},
        ])
        self.assertEqual(self.publish(reply, 'p1', 'By the west hall entrance'), public)
        self.failure(409, 'request_conflict', self.publish, reply, 'p1', 'By the east hall entrance')
        self.assertEqual(self.h('/feed', **reader)['entries'], [public])
        self.assertEqual(self.h('/article', session_id=session, question_id=question['question_id']), public)
        self.assertEqual(self.h('/next', session_id=session), {'item': None})

    def test_missing_received_reply_leaves_no_publication_or_receipt(self):
        session = self.open()['session']['session_id']
        question = self.ask(session, 'q', '签到点在哪')['question']
        original = self.answer(question, 'a', '入口旁')['answer']
        self.t('/clarification', **self.clarification_args(original))
        self.failure(409, 'awaiting_reply', self.publish, original, 'p', 'Entrance')
        self.desks.hold_reply.set()
        reply = self.answer(question, 'r', '西厅入口旁', 2)['answer']
        self.failure(409, 'awaiting_reply', self.publish, reply, 'p', 'West entrance')
        self.assertEqual(self.h('/feed', session_id=session, reader_id='guest')['entries'], [])
        self.desks.hold_reply.clear()
        self.assertEqual(self.h('/delivery/answer', session_id=session, answer_id=reply['answer_id']),
                         {'status': 'delivered'})
        publication = self.publish(reply, 'p', 'West entrance')
        self.assertEqual((publication['publish_seq'], publication['receipt_id']), (1, 'publish:p'))

    def test_foreign_reply_preserves_other_publication_and_sequence(self):
        session = self.open()['session']['session_id']
        first = self.ask(session, 'q1', '签到')['question']
        second = self.ask(session, 'q2', '资料')['question']
        self.t('/clarification', **self.clarification_args(self.answer(first, 'a1', '入口旁')['answer'], 'c1'))
        self.t('/clarification', **self.clarification_args(self.answer(second, 'a2', '稍后')['answer'], 'c2'))
        first_reply = self.answer(first, 'r1', '西厅入口旁', 2)['answer']
        second_reply = self.answer(second, 'r2', '下午四点', 2)['answer']
        second_pub = self.publish(second_reply, 'p2', 'At four in the afternoon')
        foreign = second_reply | {'question_id': first['question_id']}
        self.failure(409, 'wrong_source', self.publish, foreign, 'p1', 'Wrong topic')
        self.assertEqual(self.h('/feed', session_id=session, reader_id='guest')['entries'], [second_pub])
        self.assertEqual(self.publish(second_reply, 'p2', 'At four in the afternoon'), second_pub)
        first_pub = self.publish(first_reply, 'p1', 'By the west hall entrance')
        self.assertEqual((first_pub['publish_seq'], first_pub['entry']['original']), (2, '西厅入口旁'))
