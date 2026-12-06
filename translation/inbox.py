from dataclasses import dataclass

from translation.clause_drafts import parse_draft_delivery, store_received_draft
from translation.store import translation_transaction
from wire import ApiError, answer_turn, text


@dataclass(frozen=True)
class ReceivedAnswer:
    session_id: str
    question_id: str
    question: str
    answer_id: str
    turn: int
    clarification_id: str | None
    text: str
    source_language: str
    target_language: str


def install_inbox(db):
    db.execute('''CREATE TABLE IF NOT EXISTS received_answers (
        session_id TEXT NOT NULL, question_id TEXT NOT NULL, question TEXT NOT NULL,
        answer_id TEXT PRIMARY KEY, turn INTEGER NOT NULL CHECK (turn IN (1, 2)),
        clarification_id TEXT, text TEXT NOT NULL, source_language TEXT NOT NULL,
        target_language TEXT NOT NULL, UNIQUE (session_id, question_id, turn)
    )''')


def get_received_answer(db, answer_id):
    row = db.execute('SELECT * FROM received_answers WHERE answer_id = ?', (answer_id,)).fetchone()
    return ReceivedAnswer(**dict(row)) if row is not None else None


def list_received_answers(db, session_id, question_id):
    rows = db.execute('''SELECT * FROM received_answers
        WHERE session_id = ? AND question_id = ? ORDER BY turn''', (session_id, question_id))
    return [ReceivedAnswer(**dict(row)) for row in rows]


def _parse_delivery(data):
    fields = {key: text(data, key) for key in (
        'session_id', 'question_id', 'question', 'answer_id', 'text',
        'source_language', 'target_language')}
    turn = answer_turn(data)
    clarification_id = text(data, 'clarification_id') if turn == 2 else data.get('clarification_id')
    answer = ReceivedAnswer(**fields, turn=turn, clarification_id=clarification_id)
    if (answer.answer_id != f'{answer.question_id}/A{turn}'
            or not answer.question_id.startswith(answer.session_id + '/Q')
            or (turn == 1 and clarification_id is not None)
            or answer.source_language.casefold() == answer.target_language.casefold()):
        raise ApiError(409, 'wrong_source')
    return answer


def receive_answer(db, data, clarification_for):
    answer = _parse_delivery(data)
    with translation_transaction(db):
        old = get_received_answer(db, answer.answer_id)
        if old is not None:
            if old != answer:
                raise ApiError(409, 'answer_delivery_conflict')
            if data.get('clause_draft') is not None:
                store_received_draft(db, parse_draft_delivery(data['clause_draft']))
            return old
        if answer.turn == 2:
            clarification = clarification_for(db, answer.session_id, answer.question_id)
            original = get_received_answer(db, f'{answer.question_id}/A1')
            if (clarification is None or original is None
                    or clarification.clarification_id != answer.clarification_id
                    or clarification.original_answer_id != original.answer_id
                    or (original.session_id, original.question, original.source_language, original.target_language)
                    != (answer.session_id, answer.question, answer.source_language, answer.target_language)):
                raise ApiError(409, 'wrong_source')
        db.execute('INSERT INTO received_answers VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)',
                   tuple(getattr(answer, field) for field in ReceivedAnswer.__dataclass_fields__))
        if data.get('clause_draft') is not None:
            store_received_draft(db, parse_draft_delivery(data['clause_draft']))
        return answer
