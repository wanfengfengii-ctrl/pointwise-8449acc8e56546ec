from tests.support import ServiceTest


class ReadingTests(ServiceTest):
    def test_order_and_public_visibility(self):
        session = self.open()['session']['session_id']
        self.assertEqual(self.h('/next', session_id=session), {'item': None})
        self.assertEqual(self.h('/feed', session_id=session, reader_id='visitor')['entries'], [])
        first_receipt = self.ask(session, 'q1', '签到点在哪')
        first = first_receipt['question']
        second = self.ask(session, 'q2', '资料几点发')['question']
        self.assertEqual(self.ask(session, 'q1', '签到点在哪'), first_receipt)
        self.failure(409, 'request_conflict', self.ask, session, 'q1', '换问题')
        self.assertEqual((first['accepted_seq'], second['accepted_seq']), (1, 2))
        self.assertEqual(self.h('/next', session_id=session)['item']['question_id'], first['question_id'])
        original_receipt = self.answer(first, 'a1', '西厅')
        self.assertEqual(self.answer(first, 'a1', '西厅'), original_receipt)
        self.failure(409, 'request_conflict', self.answer, first, 'a1', '东厅')
        self.assertEqual(self.h('/next', session_id=session)['item']['question_id'], second['question_id'])
        self.answer(second, 'a2', '四点')
        first_answer = original_receipt['answer']
        publication = self.publish(first_answer, 'p1', 'West hall')
        feed = self.h('/feed', session_id=session, reader_id='visitor')
        self.assertEqual(feed['position'], 0)
        self.assertEqual(feed['entries'], [publication])
        self.assertEqual(publication['entry'], {
            'question': '签到点在哪', 'original': '西厅', 'translation': 'West hall',
            'source_language': 'zh', 'target_language': 'en',
            'sources': [{'kind': 'question', 'id': first['question_id']},
                        {'kind': 'answer', 'id': first_answer['answer_id']}],
        })
        self.assertEqual(self.h('/article', session_id=session, question_id=first['question_id']), publication)
        self.failure(404, 'not_published', self.h, '/article', session_id=session, question_id=second['question_id'])
        self.assertEqual(self.h('/feed', session_id=session, reader_id='visitor'), feed)

    def test_resume_confirmation_and_reader_isolation(self):
        session = self.open()['session']['session_id']
        first = self.ask(session, 'q1', '签到')['question']
        second = self.ask(session, 'q2', '资料')['question']
        first_pub = self.publish(self.answer(first, 'a1', '西厅')['answer'], 'p1', 'West hall')
        reader = {'session_id': session, 'reader_id': 'reader'}
        acknowledged = self.h('/feed', **reader, confirm=first_pub['publication_id'])
        self.assertEqual((acknowledged['position'], acknowledged['entries']), (1, []))
        second_pub = self.publish(self.answer(second, 'a2', '四点')['answer'], 'p2', 'At four')
        other = self.open('other')['session']['session_id']
        question = self.ask(other, 'other-q', '别场')['question']
        other_pub = self.publish(self.answer(question, 'other-a', '明天')['answer'], 'other-p', 'Tomorrow')
        self.desks.reopen()
        resumed = self.h('/feed', **reader)
        self.assertEqual((resumed['position'], resumed['entries']), (1, [second_pub]))
        self.failure(409, 'invalid_confirmation', self.h, '/feed', **reader, confirm=other_pub['publication_id'])
        self.failure(409, 'invalid_confirmation', self.h, '/feed', **reader, confirm=f'{session}/P99')
        self.assertEqual(self.h('/feed', **reader), resumed)
        self.assertEqual(self.h('/feed', session_id=session, reader_id='guest')['entries'], [first_pub, second_pub])
        self.assertEqual(self.h('/feed', session_id=other, reader_id='reader')['position'], 0)
        finished = self.h('/feed', **reader, confirm=second_pub['publication_id'])
        self.assertEqual((finished['position'], finished['entries']), (2, []))
        self.assertEqual(self.h('/feed', **reader, confirm=first_pub['publication_id']), finished)
        self.assertEqual(self.h('/feed', **reader, confirm=second_pub['publication_id']), finished)
