import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from tests.support import ServiceTest
from wire import ApiError


class ClauseFeatureTests(ServiceTest):
    def _topic(self):
        session = self.open()['session']['session_id']
        question = self.ask(session, 'q', '怎么签到')['question']
        answer = self.h('/answer', session_id=session, question_id=question['question_id'],
                        request_id='a', turn=1, clauses=['入口', '请签到'])
        return session, question, answer

    def _reviews(self, session, question, draft_id):
        r1 = self.t('/review-clause', session_id=session, question_id=question['question_id'],
                    request_id='r1', draft_id=draft_id, index=0, translation='Lobby')
        r2 = self.t('/review-clause', session_id=session, question_id=question['question_id'],
                    request_id='r2', draft_id=draft_id, index=1, translation='Sign in')
        return r1['review_id'], r2['review_id']

    def test_reserve_edit_then_publish_loses(self):
        session, question, answer = self._topic()
        reviews = self._reviews(session, question, answer['draft_id'])
        edit = self.h('/answer-edit', session_id=session, question_id=question['question_id'],
                      request_id='e', draft_id=answer['draft_id'], index=0, delete_count=0,
                      insert=['新'])
        self.assertEqual(edit['draft_id'].endswith('D2'), True)
        with self.assertRaises(ApiError) as caught:
            self.t('/publish', session_id=session, question_id=question['question_id'],
                   request_id='p', review_ids=list(reviews))
        self.assertEqual(caught.exception.status, 409)

    def test_publish_then_edit_loses(self):
        session, question, answer = self._topic()
        reviews = self._reviews(session, question, answer['draft_id'])
        published = self.t('/publish', session_id=session, question_id=question['question_id'],
                           request_id='p', review_ids=list(reviews))
        with self.assertRaises(ApiError) as caught:
            self.h('/answer-edit', session_id=session, question_id=question['question_id'],
                   request_id='e', draft_id=answer['draft_id'], index=0, delete_count=0,
                   insert=['新'])
        self.assertEqual(caught.exception.status, 409)
        # idempotent publish replay still works
        replay = self.t('/publish', session_id=session, question_id=question['question_id'],
                        request_id='p', review_ids=list(reviews))
        self.assertEqual(replay['publication_id'], published['publication_id'])


if __name__ == '__main__':
    unittest.main()
