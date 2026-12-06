from dataclasses import dataclass

from host.store import host_transaction
from wire import ApiError


@dataclass(frozen=True)
class ReaderCursor:
    session_id: str
    reader_id: str
    position: int


def install_cursors(db):
    db.execute('''CREATE TABLE IF NOT EXISTS reader_cursors (
        session_id TEXT NOT NULL REFERENCES sessions(session_id), reader_id TEXT NOT NULL,
        position INTEGER NOT NULL CHECK (position > 0), PRIMARY KEY (session_id, reader_id)
    )''')


def get_cursor(db, session_id, reader_id):
    row = db.execute('SELECT position FROM reader_cursors WHERE session_id = ? AND reader_id = ?',
                     (session_id, reader_id)).fetchone()
    return ReaderCursor(session_id, reader_id, row['position'] if row is not None else 0)


def confirm_position(db, session_id, reader_id, publication_id, publications):
    publication = next((item for item in publications if item['session_id'] == session_id
                        and item['publication_id'] == publication_id), None)
    if publication is None:
        raise ApiError(409, 'invalid_confirmation')
    with host_transaction(db):
        db.execute('''INSERT INTO reader_cursors VALUES (?, ?, ?)
            ON CONFLICT (session_id, reader_id) DO UPDATE
            SET position = MAX(reader_cursors.position, excluded.position)''',
            (session_id, reader_id, publication['publish_seq']))
        return get_cursor(db, session_id, reader_id)
