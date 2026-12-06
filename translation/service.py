import argparse
from contextlib import closing
from http.server import ThreadingHTTPServer

from translation.clause_drafts import (current_received_draft, get_received_draft,
                                        install_received_drafts, receive_draft)
from translation.clause_publication import install_clause_publications, publish_clause_answer
from translation.clarifications import get_clarification, install_clarifications, request_clarification
from translation.edit_intents import install_edit_intents, reserve_edit
from translation.inbox import install_inbox, receive_answer
from translation.publication import (find_any_publication, find_publication, install_publications,
                                     list_all_publication_payloads, list_ready_publications,
                                     publish_answer)
from translation.reviews import install_clause_reviews, register_review
from translation.store import connect_translation_store, translation_transaction
from wire import (ApiError, JsonRequestHandler, attempt_delivery, non_negative_int,
                  payload, post, text)


def initialize_translation_database(path):
    with closing(connect_translation_store(path)) as db, translation_transaction(db):
        install_inbox(db)
        install_received_drafts(db)
        install_clarifications(db)
        install_clause_reviews(db)
        install_edit_intents(db)
        install_publications(db)
        install_clause_publications(db)


def _send_clarification(peer, clarification):
    return attempt_delivery(lambda: post(peer, '/internal/clarifications', payload(clarification)))


class TranslationRequestHandler(JsonRequestHandler):
    def _pull_draft(self, db, session_id, question_id, draft_id):
        try:
            data = post(self.server.peer, '/internal/clause-drafts',
                        {'session_id': session_id, 'question_id': question_id, 'draft_id': draft_id})
        except ApiError as exc:
            if exc.status == 404:
                raise ApiError(404, 'unknown_draft') from exc
            if exc.status == 503:
                raise ApiError(202, 'handoff_pending') from exc
            raise
        return receive_draft(db, data)

    def _host_current_draft(self, session_id, question_id):
        try:
            data = post(self.server.peer, '/internal/current-clause-draft',
                        {'session_id': session_id, 'question_id': question_id})
        except ApiError as exc:
            if exc.status == 404:
                return None
            if exc.status == 503:
                raise ApiError(202, 'handoff_pending') from exc
            raise
        return data['draft_id']

    def dispatch(self, path, data):
        with closing(connect_translation_store(self.server.database)) as db:
            if path == '/internal/answers':
                return payload(receive_answer(db, data, get_clarification))
            if path == '/internal/clause-drafts':
                return payload(receive_draft(db, data))
            if path == '/internal/reserve-clause-edit':
                intent = reserve_edit(db, text(data, 'session_id'), text(data, 'question_id'),
                                      text(data, 'request_id'))
                return payload(intent)
            if path not in ('/ready', '/clarification', '/publish', '/delivery/clarification',
                            '/internal/publications', '/internal/publication', '/review-clause',
                            '/internal/current-clause-draft'):
                raise ApiError(404, 'unknown_route')
            session_id = text(data, 'session_id')
            if path == '/ready':
                return {'items': list_ready_publications(db, session_id)}
            if path == '/internal/publications':
                return {'publications': list_all_publication_payloads(db, session_id)}
            if path == '/internal/current-clause-draft':
                question_id = text(data, 'question_id')
                draft = current_received_draft(db, session_id, question_id)
                if draft is None:
                    raise ApiError(404, 'unknown_draft')
                return payload(draft)
            question_id = text(data, 'question_id')
            if path == '/internal/publication':
                return {'publication': find_any_publication(db, session_id, question_id)}
            if path == '/delivery/clarification':
                item = get_clarification(db, session_id, question_id)
                if item is None:
                    raise ApiError(404, 'unknown_clarification')
                return _send_clarification(self.server.peer, item)
            if path == '/review-clause':
                request_id = text(data, 'request_id')
                draft_id = text(data, 'draft_id')
                index = non_negative_int(data, 'index')
                translation = text(data, 'translation')
                if get_received_draft(db, draft_id) is None:
                    self._pull_draft(db, session_id, question_id, draft_id)
                review = register_review(db, session_id, question_id, draft_id, index,
                                         translation, request_id)
                return {'review_id': review.review_id, 'receipt_id': review.receipt_id}
            request_id = text(data, 'request_id')
            if path == '/publish':
                if 'review_ids' in data:
                    review_ids = data['review_ids']
                    if (not isinstance(review_ids, list) or not review_ids
                            or any(not isinstance(item, str) or not item.strip() for item in review_ids)):
                        raise ApiError(400, 'invalid_review_ids')
                    publication = publish_clause_answer(db, session_id, question_id,
                                                        list(review_ids), request_id,
                                                        self._host_current_draft)
                    return payload(publication)
                answer_id = text(data, 'answer_id')
                return payload(publish_answer(db, session_id, question_id, answer_id,
                                              request_id, text(data, 'translation')))
            answer_id = text(data, 'answer_id')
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
