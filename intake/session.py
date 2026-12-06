from dataclasses import dataclass

from host.store import host_transaction
from intake.receipts import find_intake_receipt, store_intake_receipt
from wire import ApiError, payload


@dataclass(frozen=True)
class Session:
    session_id: str
    title: str
    source_language: str
    target_language: str
    intake_open: bool


def install_sessions(db):
    db.execute('''CREATE TABLE IF NOT EXISTS sessions (
        session_id TEXT PRIMARY KEY, title TEXT NOT NULL,
        source_language TEXT NOT NULL, target_language TEXT NOT NULL,
        intake_open INTEGER NOT NULL CHECK (intake_open IN (0, 1))
    )''')


def open_session(db, request_id, title, source_language, target_language):
    if source_language.casefold() == target_language.casefold():
        raise ApiError(400, 'invalid_language_pair')
    parameters = [title, source_language, target_language]
    with host_transaction(db):
        old = find_intake_receipt(db, 'open', request_id, parameters)
        if old is not None:
            return old.result
        session = Session('S:' + request_id, title, source_language, target_language, True)
        db.execute('INSERT INTO sessions VALUES (?, ?, ?, ?, 1)',
                   (session.session_id, title, source_language, target_language))
        result = {'session': payload(session), 'receipt_id': 'open:' + request_id}
        store_intake_receipt(db, 'open', request_id, parameters, result)
        return result


def get_session(db, session_id):
    row = db.execute('SELECT * FROM sessions WHERE session_id = ?', (session_id,)).fetchone()
    if row is None:
        raise ApiError(404, 'unknown_session')
    fields = dict(row)
    fields['intake_open'] = bool(fields['intake_open'])
    return Session(**fields)


def close_intake(db, session_id):
    db.execute('UPDATE sessions SET intake_open = 0 WHERE session_id = ?', (session_id,))
