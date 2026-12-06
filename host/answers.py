from dataclasses import dataclass

from host.clarifications import get_accepted_clarification
from host.drafts import create_initial_draft, get_draft
from host.store import host_transaction
from intake.questions import get_question
from wire import ApiError, same_request


@dataclass(frozen=True)
class Answer:
    session_id: str
    question_id: str
    turn: int
    answer_id: str
    clarification_id: str | None
    text: str


@dataclass(frozen=True)
class AnswerReceipt:
    answer: Answer
    receipt_id: str


def install_answers(db):
    db.execute('''CREATE TABLE IF NOT EXISTS host_answers (
        session_id TEXT NOT NULL REFERENCES sessions(session_id),
        question_id TEXT NOT NULL REFERENCES questions(question_id),
        turn INTEGER NOT NULL CHECK (turn IN (1, 2)),
        answer_id TEXT PRIMARY KEY, clarification_id TEXT,
        text TEXT NOT NULL, request_id TEXT NOT NULL UNIQUE,
        receipt_id TEXT NOT NULL, UNIQUE (question_id, turn)
    )''')


def _answer(row):
    return Answer(*(row[key] for key in Answer.__dataclass_fields__))


def get_answer(db, answer_id):
    row = db.execute('SELECT * FROM host_answers WHERE answer_id = ?', (answer_id,)).fetchone()
    return _answer(row) if row is not None else None


def list_question_answers(db, session_id, question_id):
    rows = db.execute('''SELECT * FROM host_answers
        WHERE session_id = ? AND question_id = ? ORDER BY turn''', (session_id, question_id))
    return [_answer(row) for row in rows]


def _replay_clause_answer(db, old, clauses):
    draft = get_draft(db, f"{old['answer_id']}/D1")
    if draft is None or [clause['text'] for clause in draft.clauses] != clauses:
        raise ApiError(409, 'request_conflict')
    return AnswerReceipt(_answer(old), old['receipt_id']), draft


def submit_answer(db, session_id, question_id, turn, request_id, text, clauses=None):
    with host_transaction(db):
        old = db.execute('SELECT * FROM host_answers WHERE request_id = ?', (request_id,)).fetchone()
        if old is not None:
            if clauses is not None:
                same_request((old['session_id'], old['question_id'], old['turn']),
                             (session_id, question_id, turn))
                return _replay_clause_answer(db, old, clauses)
            same_request((old['session_id'], old['question_id'], old['turn'], old['text']),
                         (session_id, question_id, turn, text))
            return AnswerReceipt(_answer(old), old['receipt_id']), None
        get_question(db, session_id, question_id)
        if type(turn) is not int or turn not in (1, 2):
            raise ApiError(400, 'invalid_turn')
        answer_id = f'{question_id}/A{turn}'
        if get_answer(db, answer_id) is not None:
            raise ApiError(409, 'already_answered')
        clarification_id = None
        if turn == 2:
            clarification = get_accepted_clarification(db, session_id, question_id)
            if clarification is None:
                raise ApiError(409, 'no_accepted_clarification')
            clarification_id = clarification.clarification_id
        if clauses is not None:
            if turn != 1:
                raise ApiError(409, 'clause_answer_turn')
            stored_text = '\n'.join(clauses)
        else:
            stored_text = text
        answer = Answer(session_id, question_id, turn, answer_id, clarification_id, stored_text)
        receipt_id = 'answer:' + request_id
        db.execute('INSERT INTO host_answers VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                   (session_id, question_id, turn, answer_id, clarification_id, stored_text,
                    request_id, receipt_id))
        if clauses is None:
            return AnswerReceipt(answer, receipt_id), None
        draft = create_initial_draft(db, session_id, question_id, answer_id, request_id, clauses)
        return AnswerReceipt(answer, receipt_id), draft
