from dataclasses import dataclass

from translation.store import translation_transaction
from wire import ApiError


@dataclass(frozen=True)
class EditIntent:
    question_id: str
    session_id: str
    request_id: str
    generation: int


def install_edit_intents(db):
    db.execute('''CREATE TABLE IF NOT EXISTS clause_edit_intents (
        question_id TEXT PRIMARY KEY, session_id TEXT NOT NULL,
        generation INTEGER NOT NULL DEFAULT 0,
        last_request_id TEXT
    )''')


def _ensure_row(db, session_id, question_id):
    db.execute('''INSERT OR IGNORE INTO clause_edit_intents
        (question_id, session_id, generation, last_request_id) VALUES (?, ?, 0, NULL)''',
               (question_id, session_id))


def reserve_edit(db, session_id, question_id, request_id):
    from translation.clause_publication import find_clause_publication
    with translation_transaction(db):
        if find_clause_publication(db, session_id, question_id) is not None:
            raise ApiError(409, 'already_published')
        _ensure_row(db, session_id, question_id)
        row = db.execute('''SELECT generation, last_request_id FROM clause_edit_intents
            WHERE question_id = ?''', (question_id,)).fetchone()
        if row['last_request_id'] == request_id:
            return EditIntent(question_id, session_id, request_id, row['generation'])
        generation = row['generation'] + 1
        db.execute('''UPDATE clause_edit_intents SET generation = ?, last_request_id = ?
            WHERE question_id = ?''', (generation, request_id, question_id))
        return EditIntent(question_id, session_id, request_id, generation)
