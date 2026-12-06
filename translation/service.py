import argparse
from contextlib import closing
from http.server import ThreadingHTTPServer

from translation.clarifications import get_clarification, install_clarifications, request_clarification
from translation.inbox import install_inbox, receive_answer
from translation.publication import (find_publication, install_publications, list_publications,
                                     list_ready_publications, publish_answer)
from translation.store import connect_translation_store, translation_transaction
from wire import ApiError, JsonRequestHandler, attempt_delivery, payload, post, text


def initialize_translation_database(path):
    with closing(connect_translation_store(path)) as db, translation_transaction(db):
        install_inbox(db)
        install_clarifications(db)
        install_publications(db)


def _send_clarification(peer, clarification):
    return attempt_delivery(lambda: post(peer, '/internal/clarifications', payload(clarification)))


class TranslationRequestHandler(JsonRequestHandler):
    def dispatch(self, path, data):
        with closing(connect_translation_store(self.server.database)) as db:
            if path == '/internal/answers':
                return payload(receive_answer(db, data, get_clarification))
            session_id = text(data, 'session_id')
            if path == '/ready':
                return {'items': list_ready_publications(db, session_id)}
            if path == '/internal/publications':
                return {'publications': [payload(row) for row in list_publications(db, session_id)]}
            if path not in ('/clarification', '/publish', '/delivery/clarification', '/internal/publication'):
                raise ApiError(404, 'unknown_route')
            question_id = text(data, 'question_id')
            if path == '/internal/publication':
                return {'publication': payload(find_publication(db, session_id, question_id))}
            if path == '/delivery/clarification':
                item = get_clarification(db, session_id, question_id)
                if item is None:
                    raise ApiError(404, 'unknown_clarification')
                return _send_clarification(self.server.peer, item)
            request_id = text(data, 'request_id')
            answer_id = text(data, 'answer_id')
            if path == '/publish':
                return payload(publish_answer(db, session_id, question_id, answer_id,
                                              request_id, text(data, 'translation')))
            receipt = request_clarification(db, session_id, question_id, answer_id, request_id,
                                            text(data, 'text'), find_publication)
            _send_clarification(self.server.peer, receipt.clarification)
            return payload(receipt)


def make_translation_server(path, port=0, peer='', handler=TranslationRequestHandler):
    initialize_translation_database(path)
    server = ThreadingHTTPServer(('127.0.0.1', port), handler)
    server.database = path
    server.peer = peer
    return server


def main():
    parser = argparse.ArgumentParser(description='Run the translation desk')
    parser.add_argument('--database', required=True)
    parser.add_argument('--port', required=True, type=int)
    parser.add_argument('--peer', required=True)
    args = parser.parse_args()
    with make_translation_server(args.database, args.port, args.peer) as server:
        server.serve_forever()


if __name__ == '__main__':
    main()
