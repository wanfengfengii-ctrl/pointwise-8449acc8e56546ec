from dataclasses import dataclass

from translation.inbox import get_received_answer
from translation.store import translation_transaction
from wire import ApiError, same_request


@dataclass(frozen=True)
class Clarification:
    session_id: str
    question_id: str
    original_answer_id: str
    clarification_id: str
    text: str


@dataclass(frozen=True)
class ClarificationReceipt:
    clarification: Clarification
    receipt_id: str


def install_clarifications(db):
    db.execute('''CREATE TABLE IF NOT EXISTS translation_clarifications (
        session_id TEXT NOT NULL, question_id TEXT PRIMARY KEY,
        original_answer_id TEXT NOT NULL REFERENCES received_answers(answer_id),
        clarification_id TEXT NOT NULL UNIQUE, text TEXT NOT NULL,
        request_id TEXT NOT NULL UNIQUE, receipt_id TEXT NOT NULL
    )''')


def _clarification(row):
    return Clarification(*(row[key] for key in Clarification.__dataclass_fields__))


def get_clarification(db, session_id, question_id):
    row = db.execute('''SELECT * FROM translation_clarifications
        WHERE session_id = ? AND question_id = ?''', (session_id, question_id)).fetchone()
    return _clarification(row) if row is not None else None


def request_clarification(db, session_id, question_id, original_answer_id, request_id, text, publication_for):
    with translation_transaction(db):
        from translation.clause_drafts import has_received_draft
        if has_received_draft(db, session_id, question_id):
            raise ApiError(409, 'wrong_source')
        old = db.execute('SELECT * FROM translation_clarifications WHERE request_id = ?',
                         (request_id,)).fetchone()
        if old is not None:
            same_request((old['session_id'], old['question_id'], old['original_answer_id'], old['text']),
                         (session_id, question_id, original_answer_id, text))
            return ClarificationReceipt(_clarification(old), old['receipt_id'])
        original = get_received_answer(db, original_answer_id)
        if original is None:
            raise ApiError(404, 'unknown_answer')
        if (original.session_id, original.question_id, original.turn) != (session_id, question_id, 1):
            raise ApiError(409, 'wrong_source')
        if get_clarification(db, session_id, question_id) is not None:
            raise ApiError(409, 'already_clarified')
        if publication_for(db, session_id, question_id) is not None:
            raise ApiError(409, 'already_published')
        item = Clarification(session_id, question_id, original_answer_id, f'{question_id}/C1', text)
        receipt = 'clarification:' + request_id
        db.execute('INSERT INTO translation_clarifications VALUES (?, ?, ?, ?, ?, ?, ?)',
                   (session_id, question_id, original_answer_id, item.clarification_id, text, request_id, receipt))
        return ClarificationReceipt(item, receipt)
