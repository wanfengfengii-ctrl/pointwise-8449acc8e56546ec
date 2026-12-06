from dataclasses import dataclass

from wire import ApiError


@dataclass(frozen=True)
class Question:
    session_id: str
    question_id: str
    accepted_seq: int
    question: str


def install_questions(db):
    db.execute('''CREATE TABLE IF NOT EXISTS questions (
        session_id TEXT NOT NULL REFERENCES sessions(session_id),
        question_id TEXT PRIMARY KEY, accepted_seq INTEGER NOT NULL,
        question TEXT NOT NULL, UNIQUE (session_id, accepted_seq)
    )''')


def add_question(db, session_id, question):
    row = db.execute('SELECT COALESCE(MAX(accepted_seq), 0) + 1 FROM questions WHERE session_id = ?',
                     (session_id,)).fetchone()
    seq = row[0]
    item = Question(session_id, f'{session_id}/Q{seq}', seq, question)
    db.execute('INSERT INTO questions VALUES (?, ?, ?, ?)',
               (item.session_id, item.question_id, item.accepted_seq, item.question))
    return item


def get_question(db, session_id, question_id):
    row = db.execute('SELECT * FROM questions WHERE session_id = ? AND question_id = ?',
                     (session_id, question_id)).fetchone()
    if row is None:
        raise ApiError(404, 'unknown_question')
    return Question(**dict(row))


def list_accepted_questions(db, session_id):
    rows = db.execute('SELECT * FROM questions WHERE session_id = ? ORDER BY accepted_seq',
                      (session_id,))
    return [Question(**dict(row)) for row in rows]
