from dataclasses import dataclass

from intake.questions import get_question
from wire import ApiError


@dataclass(frozen=True)
class AcceptedClarification:
    session_id: str
    question_id: str
    original_answer_id: str
    clarification_id: str
    text: str


def install_accepted_clarifications(db):
    db.execute('''CREATE TABLE IF NOT EXISTS host_clarifications (
        session_id TEXT NOT NULL REFERENCES sessions(session_id),
        question_id TEXT PRIMARY KEY REFERENCES questions(question_id),
        original_answer_id TEXT NOT NULL REFERENCES host_answers(answer_id),
        clarification_id TEXT NOT NULL UNIQUE, text TEXT NOT NULL
    )''')


def get_accepted_clarification(db, session_id, question_id):
    row = db.execute('''SELECT * FROM host_clarifications
        WHERE session_id = ? AND question_id = ?''', (session_id, question_id)).fetchone()
    return AcceptedClarification(**dict(row)) if row is not None else None


def accept_clarification(db, notice):
    get_question(db, notice.session_id, notice.question_id)
    original = db.execute('''SELECT 1 FROM host_answers
        WHERE session_id = ? AND question_id = ? AND answer_id = ? AND turn = 1''',
        (notice.session_id, notice.question_id, notice.original_answer_id)).fetchone()
    if original is None or notice.clarification_id != f'{notice.question_id}/C1':
        raise ApiError(409, 'wrong_source')
    old = get_accepted_clarification(db, notice.session_id, notice.question_id)
    if old is not None:
        if old != notice:
            raise ApiError(409, 'clarification_conflict')
        return old
    db.execute('INSERT INTO host_clarifications VALUES (?, ?, ?, ?, ?)',
               (notice.session_id, notice.question_id, notice.original_answer_id,
                notice.clarification_id, notice.text))
    return notice
