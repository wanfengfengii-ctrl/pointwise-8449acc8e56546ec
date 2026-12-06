import tempfile
import unittest
from pathlib import Path
from threading import Event, Thread

from intake.service import HostRequestHandler, make_host_server
from translation.service import TranslationRequestHandler, make_translation_server
from wire import ApiError, post


class ControllableHost(HostRequestHandler):
    def dispatch(self, path, data):
        if path == '/internal/clarifications' and self.server.hold_clarification.is_set():
            raise ApiError(503, 'delivery_held')
        return super().dispatch(path, data)


class ControllableTranslation(TranslationRequestHandler):
    def dispatch(self, path, data):
        if path == '/internal/answers' and data.get('turn') == 2 and self.server.hold_reply.is_set():
            raise ApiError(503, 'delivery_held')
        return super().dispatch(path, data)

    def respond(self, status, value):
        if self.path == '/clarification' and status == 200 and self.server.drop_response.is_set():
            self.server.drop_response.clear()
            self.close_connection = True
            return
        super().respond(status, value)


class Desks:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.workers = []
        self.hold_clarification = Event()
        self.drop_response = Event()
        self.hold_reply = Event()

    def start(self):
        self.host = make_host_server(self.directory / 'host.sqlite', handler=ControllableHost)
        try:
            self.translation = make_translation_server(self.directory / 'translation.sqlite',
                                                       handler=ControllableTranslation)
        except BaseException:
            self.host.server_close()
            raise
        self.host_url = f'http://127.0.0.1:{self.host.server_port}'
        self.translation_url = f'http://127.0.0.1:{self.translation.server_port}'
        self.host.peer, self.translation.peer = self.translation_url, self.host_url
        self.host.hold_clarification = self.hold_clarification
        self.translation.drop_response = self.drop_response
        self.translation.hold_reply = self.hold_reply
        for server in (self.host, self.translation):
            thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02})
            thread.start()
            self.workers.append((server, thread))

    def stop(self):
        for server, thread in reversed(self.workers):
            server.shutdown()
            server.server_close()
            thread.join()
        self.workers.clear()

    def reopen(self):
        self.stop()
        self.start()

    def h(self, path, **data):
        return post(self.host_url, path, data)

    def t(self, path, **data):
        return post(self.translation_url, path, data)


class ServiceTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.desks = Desks(directory.name)
        self.addCleanup(self.desks.stop)
        self.desks.start()
        self.h = self.desks.h
        self.t = self.desks.t

    def open(self, name='talk', title='公益讲座'):
        return self.h('/open', request_id=name, title=title, source_language='zh', target_language='en')

    def ask(self, session, name, question):
        return self.h('/ask', session_id=session, request_id=name, question=question)

    def answer(self, question, name, text, turn=1):
        return self.h('/answer', session_id=question['session_id'], question_id=question['question_id'],
                      request_id=name, turn=turn, text=text)

    def clarification_args(self, answer, name='c1', text='指东厅还是西厅'):
        return {key: answer[key] for key in ('session_id', 'question_id', 'answer_id')} | {
            'request_id': name, 'text': text}

    def publish(self, answer, name, translation):
        fields = {key: answer[key] for key in ('session_id', 'question_id', 'answer_id')}
        return self.t('/publish', **fields, request_id=name, translation=translation)

    def failure(self, status, code, action, *args, **kwargs):
        with self.assertRaises(ApiError) as caught:
            action(*args, **kwargs)
        self.assertEqual((caught.exception.status, caught.exception.code), (status, code))
