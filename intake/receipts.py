import json
from dataclasses import dataclass

from wire import encode, same_request


@dataclass(frozen=True)
class IntakeReceipt:
    request_id: str
    result: dict


def install_intake_receipts(db):
    db.execute('''CREATE TABLE IF NOT EXISTS intake_receipts (
        operation TEXT NOT NULL, request_id TEXT NOT NULL,
        parameters TEXT NOT NULL, result TEXT NOT NULL,
        PRIMARY KEY (operation, request_id)
    )''')


def find_intake_receipt(db, operation, request_id, parameters):
    row = db.execute('''SELECT parameters, result FROM intake_receipts
        WHERE operation = ? AND request_id = ?''', (operation, request_id)).fetchone()
    if row is None:
        return None
    same_request(json.loads(row['parameters']), parameters)
    return IntakeReceipt(request_id, json.loads(row['result']))


def store_intake_receipt(db, operation, request_id, parameters, result):
    db.execute('INSERT INTO intake_receipts VALUES (?, ?, ?, ?)',
               (operation, request_id, encode(parameters), encode(result)))
