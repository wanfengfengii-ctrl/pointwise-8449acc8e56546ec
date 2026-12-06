from dataclasses import dataclass

from closing.booklet import Booklet, assemble_booklet, load_booklet, load_session_booklet, store_booklet
from closing.reconcile import reconcile_session
from host.store import host_transaction
from intake.questions import list_accepted_questions
from intake.session import close_intake, get_session
from wire import ApiError, same_request


@dataclass(frozen=True)
class CloseResult:
    status: str
    booklet: Booklet | None


def install_close_requests(db):
    db.execute('''CREATE TABLE IF NOT EXISTS close_requests (
        request_id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(session_id),
        booklet_number TEXT REFERENCES booklets(booklet_number)
    )''')


def find_successful_close(db, request_id):
    row = db.execute('SELECT booklet_number FROM close_requests WHERE request_id = ?', (request_id,)).fetchone()
    if row is None or row['booklet_number'] is None:
        return None
    return load_booklet(db, row['booklet_number'])


def _attach(db, request_id, booklet):
    db.execute('UPDATE close_requests SET booklet_number = ? WHERE request_id = ?',
               (booklet.booklet_number, request_id))
    return CloseResult('issued', booklet)


def request_close(db, session_id, request_id, publications_for):
    with host_transaction(db):
        old = db.execute('SELECT session_id FROM close_requests WHERE request_id = ?', (request_id,)).fetchone()
        if old is not None:
            same_request(old['session_id'], session_id)
        session = get_session(db, session_id)
        if old is None:
            db.execute('INSERT INTO close_requests VALUES (?, ?, NULL)', (request_id, session_id))
        close_intake(db, session_id)
        existing = load_session_booklet(db, session_id)
        if existing is not None:
            return _attach(db, request_id, existing)
        accepted = list_accepted_questions(db, session_id)

    try:
        publications = publications_for(session_id) if accepted else []
    except ApiError as exc:
        if exc.status != 503:
            raise
        return CloseResult('pending', None)
    reconciliation = reconcile_session(session_id, accepted, publications)

    with host_transaction(db):
        existing = load_session_booklet(db, session_id)
        if existing is not None:
            return _attach(db, request_id, existing)
        if reconciliation.missing_question_ids:
            return CloseResult('pending', None)
        booklet = assemble_booklet(session, reconciliation, request_id)
        store_booklet(db, booklet)
        return _attach(db, request_id, booklet)
