from contextlib import contextmanager
import sqlite3


def connect_translation_store(path):
    db = sqlite3.connect(path, timeout=10, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys = ON')
    return db


@contextmanager
def translation_transaction(db):
    db.execute('BEGIN IMMEDIATE')
    with db:
        yield db
