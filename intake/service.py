import argparse
from contextlib import closing
from http.server import ThreadingHTTPServer

from closing.booklet import install_booklets
from closing.issue import install_close_requests, request_close
from closing.lookup import get_booklet_by_close_request, get_booklet_by_number
from host.answers import install_answers, submit_answer
from host.clarifications import install_accepted_clarifications
from host.drafts import (draft_payload, find_edit_receipt, get_draft, has_clause_answer,
                         install_clause_drafts, submit_clause_edit)
from host.handoff import (current_clause_draft, deliver_answer, deliver_draft,
                          receive_clarification, reserve_clause_edit)
from host.queue import next_work
from host.store import connect_host_store, host_transaction
from intake.admission import admit_question
from intake.questions import install_questions
from intake.receipts import install_intake_receipts
from intake.session import get_session, install_sessions, open_session
from reading.article import make_reader_article
from reading.cursors import install_cursors
from reading.feed import read_feed
from wire import (ApiError, JsonRequestHandler, answer_turn, clause_list, non_negative_int,
                  payload, post, text)


def initialize_host_database(path):
    with closing(connect_host_store(path)) as db, host_transaction(db):
        install_sessions(db)
        install_questions(db)
        install_intake_receipts(db)
        install_answers(db)
        install_clause_drafts(db)
        install_accepted_clarifications(db)
        install_booklets(db)
        install_close_requests(db)
        install_cursors(db)


class HostRequestHandler(JsonRequestHandler):
    def publications_for(self, session_id):
        data = post(self.server.peer, '/internal/publications', {'session_id': session_id})
        return data['publications']

    def _submit_answer(self, db, data):
        session_id = text(data, 'session_id')
        question_id = text(data, 'question_id')
        request_id = text(data, 'request_id')
        turn = answer_turn(data)
        if 'clauses' in data and 'text' in data:
            raise ApiError(400, 'expected_one_answer_key')
        if 'clauses' in data:
            clauses = clause_list(data, 'clauses')
            receipt, draft = submit_answer(db, session_id, question_id, turn, request_id,
                                           None, clauses=clauses)
            return {'draft_id': draft.draft_id, 'receipt_id': receipt.receipt_id}, draft
        receipt, draft = submit_answer(db, session_id, question_id, turn, request_id,
                                       text(data, 'text'))
        return payload(receipt), draft

    def _answer_edit(self, db, data):
        session_id = text(data, 'session_id')
        question_id = text(data, 'question_id')
        request_id = text(data, 'request_id')
        base_draft_id = text(data, 'draft_id')
        index = non_negative_int(data, 'index')
        delete_count = non_negative_int(data, 'delete_count')
        if 'insert' not in data or not isinstance(data['insert'], list):
            raise ApiError(400, 'invalid_insert')
        insert = clause_list(data, 'insert') if data['insert'] else []
        get_session(db, session_id)
        if has_clause_answer(db, session_id, question_id) is False:
            raise ApiError(404, 'unknown_draft')
        if find_edit_receipt(db, request_id) is None:
            reserve_clause_edit(self.server.peer, session_id, question_id, request_id)
        draft = submit_clause_edit(db, session_id, question_id, base_draft_id,
                                   index, delete_count, insert, request_id)
        return {'draft_id': draft.draft_id, 'receipt_id': draft.receipt_id}, draft

    def dispatch(self, path, data):
        with closing(connect_host_store(self.server.database)) as db:
            if path == '/open':
                return open_session(db, text(data, 'request_id'), text(data, 'title'),
                                    text(data, 'source_language'), text(data, 'target_language'))
            if path == '/booklet':
                if ('booklet_number' in data) == ('request_id' in data):
                    raise ApiError(400, 'expected_one_booklet_key')
                if 'booklet_number' in data:
                    return payload(get_booklet_by_number(db, text(data, 'booklet_number')))
                return payload(get_booklet_by_close_request(db, text(data, 'request_id')))
            if path == '/internal/clarifications':
                return payload(receive_clarification(db, data))
            if path == '/internal/clause-drafts':
                session_id = text(data, 'session_id')
                question_id = text(data, 'question_id')
                draft_id = text(data, 'draft_id')
                draft = get_draft(db, draft_id)
                if draft is None or (draft.session_id, draft.question_id) != (session_id, question_id):
                    raise ApiError(404, 'unknown_draft')
                return draft_payload(draft)
            if path == '/internal/current-clause-draft':
                session_id = text(data, 'session_id')
                question_id = text(data, 'question_id')
                draft = current_clause_draft(db, session_id, question_id)
                if draft is None:
                    raise ApiError(404, 'unknown_draft')
                return draft_payload(draft)
            if path not in ('/ask', '/next', '/answer', '/answer-edit', '/delivery/answer',
                            '/close', '/feed', '/article'):
                raise ApiError(404, 'unknown_route')
            session_id = text(data, 'session_id')
            if path == '/ask':
                return admit_question(db, session_id, text(data, 'request_id'), text(data, 'question'))
            if path == '/next':
                with host_transaction(db, write=False):
                    return {'item': payload(next_work(db, session_id))}
            if path == '/answer':
                result, _draft = self._submit_answer(db, data)
                answer_id = text(data, 'question_id') + '/A' + str(answer_turn(data))
                deliver_answer(db, self.server.peer, session_id, answer_id)
                return result
            if path == '/answer-edit':
                result, draft = self._answer_edit(db, data)
                try:
                    delivery = deliver_draft(db, self.server.peer, draft)
                except ApiError as exc:
                    if exc.status != 503:
                        raise
                    raise ApiError(202, 'handoff_pending') from exc
                if delivery['status'] != 'delivered':
                    raise ApiError(202, 'handoff_pending')
                return result
            if path == '/delivery/answer':
                answer_id = text(data, 'answer_id')
                draft = get_draft(db, answer_id + '/D1')
                if draft is not None:
                    return deliver_draft(db, self.server.peer, draft)
                return deliver_answer(db, self.server.peer, session_id, answer_id)
            if path == '/close':
                return payload(request_close(db, session_id, text(data, 'request_id'), self.publications_for))
            if path == '/feed':
                confirm = text(data, 'confirm') if data.get('confirm') is not None else None
                return payload(read_feed(db, session_id, text(data, 'reader_id'), confirm, self.publications_for))
            get_session(db, session_id)
            source = post(self.server.peer, '/internal/publication',
                          {'session_id': session_id, 'question_id': text(data, 'question_id')})
            if source['publication'] is None:
                raise ApiError(404, 'not_published')
            return payload(make_reader_article(session_id, source['publication']))


def make_host_server(path, port=0, peer='', handler=HostRequestHandler):
    initialize_host_database(path)
    server = ThreadingHTTPServer(('127.0.0.1', port), handler)
    server.database = path
    server.peer = peer
    return server


def main():
    parser = argparse.ArgumentParser(description='Run the host and closing desk')
    parser.add_argument('--database', required=True)
    parser.add_argument('--port', required=True, type=int)
    parser.add_argument('--peer', required=True)
    args = parser.parse_args()
    with make_host_server(args.database, args.port, args.peer) as server:
        server.serve_forever()


if __name__ == '__main__':
    main()
