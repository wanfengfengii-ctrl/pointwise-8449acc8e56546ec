from host.answers import get_answer
from host.clarifications import AcceptedClarification, accept_clarification
from host.drafts import current_draft, draft_payload, get_draft
from host.store import host_transaction
from intake.questions import get_question
from intake.session import get_session
from wire import ApiError, attempt_delivery, payload, post, text


def make_answer_delivery(db, session_id, answer_id):
    answer = get_answer(db, answer_id)
    if answer is None or answer.session_id != session_id:
        raise ApiError(404, 'unknown_answer')
    question = get_question(db, session_id, answer.question_id)
    session = get_session(db, session_id)
    delivery = {**payload(answer), 'question': question.question,
                'source_language': session.source_language, 'target_language': session.target_language}
    draft = get_draft(db, f'{answer_id}/D1')
    if draft is not None:
        delivery['clause_draft'] = draft_payload(draft)
    return delivery


def deliver_answer(db, peer, session_id, answer_id):
    delivery = make_answer_delivery(db, session_id, answer_id)
    return attempt_delivery(lambda: post(peer, '/internal/answers', delivery))


def deliver_draft(db, peer, draft):
    return attempt_delivery(lambda: post(peer, '/internal/clause-drafts', draft_payload(draft)))


def current_clause_draft(db, session_id, question_id):
    get_question(db, session_id, question_id)
    return current_draft(db, session_id, question_id)


def reserve_clause_edit(peer, session_id, question_id, request_id):
    try:
        return post(peer, '/internal/reserve-clause-edit',
                    {'session_id': session_id, 'question_id': question_id, 'request_id': request_id})
    except ApiError as exc:
        if exc.status == 503:
            raise ApiError(202, 'handoff_pending') from exc
        raise


def receive_clarification(db, data):
    notice = AcceptedClarification(**{key: text(data, key)
                                      for key in AcceptedClarification.__dataclass_fields__})
    with host_transaction(db):
        return accept_clarification(db, notice)
