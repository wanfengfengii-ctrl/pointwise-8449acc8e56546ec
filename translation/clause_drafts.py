from dataclasses import dataclass

from translation.store import translation_transaction
from wire import ApiError, text


@dataclass(frozen=True)
class ReceivedDraft:
    draft_id: str
    session_id: str
    question_id: str
    answer_id: str
    version: int
    base_draft_id: str | None
    request_id: str
    clauses: list[dict]


def install_received_drafts(db):
    db.execute('''CREATE TABLE IF NOT EXISTS received_drafts (
        draft_id TEXT PRIMARY KEY, session_id TEXT NOT NULL, question_id TEXT NOT NULL,
        answer_id TEXT NOT NULL, version INTEGER NOT NULL, base_draft_id TEXT,
        request_id TEXT NOT NULL, UNIQUE (question_id, version)
    )''')
    db.execute('''CREATE TABLE IF NOT EXISTS received_clause_identities (
        clause_uid TEXT PRIMARY KEY, question_id TEXT NOT NULL, text TEXT NOT NULL,
        origin_draft_id TEXT NOT NULL, origin_index INTEGER NOT NULL
    )''')
    db.execute('''CREATE TABLE IF NOT EXISTS received_draft_clauses (
        draft_id TEXT NOT NULL REFERENCES received_drafts(draft_id),
        clause_uid TEXT NOT NULL REFERENCES received_clause_identities(clause_uid),
        position INTEGER NOT NULL, PRIMARY KEY (draft_id, position),
        UNIQUE (draft_id, clause_uid)
    )''')


def _draft(row, db):
    clauses = [dict(item) for item in db.execute('''SELECT m.clause_uid, m.draft_id,
        i.question_id, m.position, i.text, i.origin_draft_id, i.origin_index
        FROM received_draft_clauses m
        JOIN received_clause_identities i ON i.clause_uid = m.clause_uid
        WHERE m.draft_id = ? ORDER BY m.position''', (row['draft_id'],))]
    return ReceivedDraft(row['draft_id'], row['session_id'], row['question_id'], row['answer_id'],
                         row['version'], row['base_draft_id'], row['request_id'], clauses)


def get_received_draft(db, draft_id):
    row = db.execute('SELECT * FROM received_drafts WHERE draft_id = ?', (draft_id,)).fetchone()
    return _draft(row, db) if row is not None else None


def current_received_draft(db, session_id, question_id):
    row = db.execute('''SELECT * FROM received_drafts
        WHERE session_id = ? AND question_id = ? ORDER BY version DESC LIMIT 1''',
                     (session_id, question_id)).fetchone()
    return _draft(row, db) if row is not None else None


def has_received_draft(db, session_id, question_id):
    row = db.execute('''SELECT 1 FROM received_drafts
        WHERE session_id = ? AND question_id = ? LIMIT 1''', (session_id, question_id)).fetchone()
    return row is not None


def parse_draft_delivery(data):
    fields = {key: text(data, key) for key in
              ('draft_id', 'session_id', 'question_id', 'answer_id', 'request_id')}
    version = data.get('version')
    if type(version) is not int or version < 1:
        raise ApiError(400, 'invalid_version')
    base = data.get('base_draft_id')
    if base is not None and not isinstance(base, str):
        raise ApiError(400, 'invalid_base_draft_id')
    clauses = data.get('clauses')
    if not isinstance(clauses, list) or not clauses:
        raise ApiError(400, 'invalid_clauses')
    checked = []
    for position, clause in enumerate(clauses):
        if not isinstance(clause, dict):
            raise ApiError(400, 'invalid_clauses')
        uid = clause.get('clause_uid')
        clause_text = clause.get('text')
        origin_draft_id = clause.get('origin_draft_id')
        origin_index = clause.get('origin_index')
        if (not isinstance(uid, str) or not uid.strip() or not isinstance(clause_text, str)
                or not clause_text.strip() or not isinstance(origin_draft_id, str)
                or type(origin_index) is not int or origin_index < 0
                or clause.get('position') != position or clause.get('draft_id') != fields['draft_id']
                or clause.get('question_id') != fields['question_id']):
            raise ApiError(400, 'invalid_clauses')
        checked.append({'clause_uid': uid, 'draft_id': fields['draft_id'],
                        'question_id': fields['question_id'], 'position': position,
                        'text': clause_text, 'origin_draft_id': origin_draft_id,
                        'origin_index': origin_index})
    return ReceivedDraft(fields['draft_id'], fields['session_id'], fields['question_id'],
                         fields['answer_id'], version, base, fields['request_id'], checked)


def receive_draft(db, data):
    draft = parse_draft_delivery(data)
    with translation_transaction(db):
        return store_received_draft(db, draft)


def store_received_draft(db, draft):
    old = get_received_draft(db, draft.draft_id)
    if old is not None:
        if old != draft:
            raise ApiError(409, 'draft_delivery_conflict')
        return old
    if draft.base_draft_id is not None and get_received_draft(db, draft.base_draft_id) is None:
        raise ApiError(409, 'wrong_source')
    db.execute('''INSERT INTO received_drafts
        (draft_id, session_id, question_id, answer_id, version, base_draft_id, request_id)
        VALUES (?, ?, ?, ?, ?, ?, ?)''',
               (draft.draft_id, draft.session_id, draft.question_id, draft.answer_id,
                draft.version, draft.base_draft_id, draft.request_id))
    for clause in draft.clauses:
        db.execute('''INSERT OR IGNORE INTO received_clause_identities
            (clause_uid, question_id, text, origin_draft_id, origin_index)
            VALUES (?, ?, ?, ?, ?)''',
                   (clause['clause_uid'], draft.question_id, clause['text'],
                    clause['origin_draft_id'], clause['origin_index']))
        db.execute('''INSERT INTO received_draft_clauses (draft_id, clause_uid, position)
            VALUES (?, ?, ?)''', (draft.draft_id, clause['clause_uid'], clause['position']))
    return draft
