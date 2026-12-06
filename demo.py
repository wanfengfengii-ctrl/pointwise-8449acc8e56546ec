import json
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from intake.service import make_host_server
from translation.service import make_translation_server
from wire import encode, post


def main():
    sample = json.loads((Path(__file__).parent / 'samples' / 'dialogue.json').read_text(encoding='utf-8'))
    sign_in, handouts = sample['questions']
    with ExitStack() as stack:
        directory = Path(stack.enter_context(TemporaryDirectory()))
        host = stack.enter_context(make_host_server(directory / 'host.sqlite'))
        translation = stack.enter_context(make_translation_server(directory / 'translation.sqlite'))
        host_url = f'http://127.0.0.1:{host.server_port}'
        translation_url = f'http://127.0.0.1:{translation.server_port}'
        host.peer, translation.peer = translation_url, host_url
        for server in (host, translation):
            worker = Thread(target=server.serve_forever)
            worker.start()
            stack.callback(worker.join)
            stack.callback(server.shutdown)
        source, target = sample['language_pair']
        opened = post(host_url, '/open', {'request_id': 'talk', 'title': sample['title'],
                                         'source_language': source, 'target_language': target})
        session = {'session_id': opened['session']['session_id']}
        for index, question in enumerate((sign_in, handouts), 1):
            post(host_url, '/ask', {**session, 'request_id': f'ask-{index}', 'question': question['question']})
        topics = []
        for index, question in enumerate((sign_in, handouts), 1):
            item = post(host_url, '/next', session)['item']
            assert item['question'] == question['question']
            topic = {**session, 'question_id': item['question_id']}
            answer = post(host_url, '/answer', {**topic, 'turn': 1, 'request_id': f'answer-{index}',
                                                'text': question['answer']})['answer']
            topics.append({**topic, 'answer_id': answer['answer_id']})
        first, second = topics
        post(translation_url, '/clarification', {**first, 'request_id': 'clarify-1',
                                                 'text': sign_in['clarification']})
        first_publication = post(translation_url, '/publish', {**second, 'request_id': 'publish-2',
                                                              'translation': handouts['translation']})
        reader = {**session, 'reader_id': 'visitor'}
        post(host_url, '/feed', {**reader, 'confirm': first_publication['publication_id']})
        close = {**session, 'request_id': 'close-1'}
        assert post(host_url, '/close', close) == {'status': 'pending', 'booklet': None}
        work = post(host_url, '/next', session)['item']
        assert (work['question_id'], work['turn']) == (first['question_id'], 2)
        reply = post(host_url, '/answer', {**first, 'turn': 2, 'request_id': 'reply-1',
                                          'text': sign_in['reply']})['answer']
        post(translation_url, '/publish', {**first, 'answer_id': reply['answer_id'],
                                           'request_id': 'publish-1', 'translation': sign_in['translation']})
        feed = post(host_url, '/feed', reader)
        fixed = post(host_url, '/close', close)
        assert post(host_url, '/booklet', {'request_id': 'close-1'}) == fixed
        actual = [item['entry']['question'] for item in fixed['booklet']['entries']]
        expected = ['资料几点发', '签到点在哪']
        read_back = [item['entry']['original'] for item in feed['entries']]
        assert actual == expected
        assert read_back == ['西厅入口旁']
        print('POINTWISE_SCENARIO ' + encode({
            'case_id': 'v5.booklet_order', 'input': sample, 'expected': expected, 'actual': actual,
            'downstream_expected': ['西厅入口旁'], 'downstream_actual': read_back,
            'code_paths': ['translation/publication.py', 'closing/reconcile.py', 'closing/booklet.py',
                           'reading/resume.py'],
            'oracle': '资料先刊所以排第一。读者已确认资料，只接读签到题的西厅续答。'
        }))
        print(json.dumps(fixed, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
