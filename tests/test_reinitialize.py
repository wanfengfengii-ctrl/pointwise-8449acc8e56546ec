from intake.service import initialize_host_database
from tests.support import ServiceTest
from translation.service import initialize_translation_database


class ReinitializeTests(ServiceTest):
    def test_repeat_initialization_preserves_business_data_and_open_receipt(self):
        opened = self.open()
        session = opened['session']['session_id']
        self.assertTrue(opened['session']['intake_open'])
        self.assertEqual(self.open(), opened)
        self.failure(409, 'request_conflict', self.open, 'talk', '另一标题')
        accepted = self.ask(session, 'q1', ' 签到点在哪 ')
        first = self.answer(accepted['question'], 'a1', '西厅')
        published = self.publish(first['answer'], 'p1', 'West hall')
        reader = {'session_id': session, 'reader_id': 'repeat'}
        position = self.h('/feed', **reader, confirm=published['publication_id'])
        self.desks.stop()
        for _ in range(2):
            initialize_host_database(self.desks.directory / 'host.sqlite')
            initialize_translation_database(self.desks.directory / 'translation.sqlite')
        self.desks.start()
        self.assertEqual(self.open(), opened)
        self.assertEqual(self.ask(session, 'q1', ' 签到点在哪 '), accepted)
        self.assertEqual(self.answer(accepted['question'], 'a1', '西厅'), first)
        self.assertEqual(self.publish(first['answer'], 'p1', 'West hall'), published)
        self.assertEqual(self.h('/feed', **reader), position)
        second = self.ask(session, 'q2', '领资料')['question']
        next_publication = self.publish(self.answer(second, 'a2', '出口')['answer'], 'p2', 'Exit')
        self.assertEqual((second['accepted_seq'], next_publication['publish_seq']), (2, 2))
        self.assertEqual(self.h('/feed', **reader)['entries'], [next_publication])
