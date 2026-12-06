from tests.support import ServiceTest


class ClosingTests(ServiceTest):
    def test_close_intake_keep_old_receipts_and_freeze_publication_order(self):
        session = self.open()['session']['session_id']
        first_receipt = self.ask(session, 'q1', '签到')
        first = first_receipt['question']
        second = self.ask(session, 'q2', '资料')['question']
        first_answer = self.answer(first, 'a1', '西厅')['answer']
        second_answer = self.answer(second, 'a2', '四点')['answer']
        second_publication = self.publish(second_answer, 'p2', 'At four')
        self.assertEqual(self.h('/close', session_id=session, request_id='close'),
                         {'status': 'pending', 'booklet': None})
        self.assertEqual(self.h('/booklet', request_id='close'), {'status': 'not_issued', 'booklet': None})
        self.assertEqual(self.ask(session, 'q1', '签到'), first_receipt)
        self.failure(409, 'request_conflict', self.ask, session, 'q1', '新正文')
        self.failure(409, 'intake_closed', self.ask, session, 'q3', '还有问题')
        other = self.open('another')['session']['session_id']
        self.failure(409, 'request_conflict', self.h, '/close', session_id=other, request_id='close')
        self.ask(other, 'other-q', '保留收问入口')
        first_publication = self.publish(first_answer, 'p1', 'West hall')
        fixed = self.h('/close', session_id=session, request_id='close')
        self.assertEqual(fixed['status'], 'issued')
        self.assertEqual([item['entry']['question'] for item in fixed['booklet']['entries']], ['资料', '签到'])
        self.assertEqual(fixed['booklet']['entries'], [second_publication, first_publication])
        self.assertEqual(fixed['booklet']['receipt_id'], 'close:close')
        self.desks.reopen()
        self.assertEqual(self.h('/booklet', request_id='close'), fixed)
        self.assertEqual(self.h('/booklet', booklet_number=fixed['booklet']['booklet_number']), fixed)
        self.assertEqual(self.h('/feed', session_id=session, reader_id='guest')['entries'],
                         [second_publication, first_publication])

    def test_empty_booklet_reopens_and_close_id_cannot_move(self):
        first = self.open('empty')['session']['session_id']
        fixed = self.h('/close', session_id=first, request_id='clear-room')
        self.assertEqual(fixed['status'], 'issued')
        self.assertEqual(fixed['booklet']['entries'], [])
        self.assertEqual(fixed['booklet']['receipt_id'], 'close:clear-room')
        self.desks.reopen()
        self.assertEqual(self.h('/close', session_id=first, request_id='clear-room'), fixed)
        self.assertEqual(self.h('/booklet', request_id='clear-room'), fixed)
        self.assertEqual(self.h('/booklet', booklet_number=fixed['booklet']['booklet_number']), fixed)
        self.assertEqual(self.h('/close', session_id=first, request_id='another-close'), fixed)
        self.assertEqual(self.h('/booklet', request_id='another-close'), fixed)
        other = self.open('other')['session']['session_id']
        self.failure(409, 'request_conflict', self.h, '/close', session_id=other, request_id='clear-room')
        self.assertEqual(self.ask(other, 'other-q', '还能提问')['question']['accepted_seq'], 1)
