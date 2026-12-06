import json
from dataclasses import dataclass

from wire import encode, payload


@dataclass(frozen=True)
class Booklet:
    booklet_number: str
    session_id: str
    title: str
    entries: list[dict]
    receipt_id: str


def install_booklets(db):
    db.execute('''CREATE TABLE IF NOT EXISTS booklets (
        booklet_number TEXT PRIMARY KEY,
        session_id TEXT NOT NULL UNIQUE REFERENCES sessions(session_id),
        snapshot TEXT NOT NULL
    )''')


def assemble_booklet(session, reconciliation, request_id):
    entries = sorted(reconciliation.publications, key=lambda item: item['publish_seq'])
    return Booklet(f'{session.session_id}/booklet', session.session_id, session.title,
                   entries, 'close:' + request_id)


def store_booklet(db, booklet):
    db.execute('INSERT INTO booklets VALUES (?, ?, ?)',
               (booklet.booklet_number, booklet.session_id, encode(payload(booklet))))


def load_booklet(db, booklet_number):
    row = db.execute('SELECT snapshot FROM booklets WHERE booklet_number = ?', (booklet_number,)).fetchone()
    return Booklet(**json.loads(row['snapshot'])) if row is not None else None


def load_session_booklet(db, session_id):
    row = db.execute('SELECT snapshot FROM booklets WHERE session_id = ?', (session_id,)).fetchone()
    return Booklet(**json.loads(row['snapshot'])) if row is not None else None
