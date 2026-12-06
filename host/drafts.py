import json
import uuid
from dataclasses import dataclass

from host.store import host_transaction
from intake.questions import get_question
from wire import ApiError, same_request


@dataclass(frozen=True)
class ClauseDraft:
    draft_id: str
    session_id: str
    question_id: str
    answer_id: str
    version: int
    base_draft_id: str | None
    index: int
    delete_count: int
    request_id: str
    receipt_id: str
    clauses: list[dict]


def install_clause_drafts(db):
    db.execute('''CREATE TABLE IF NOT EXISTS clause_drafts (
        draft_id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(session_id),
        question_id TEXT NOT NULL REFERENCES questions(question_id), answer_id TEXT NOT NULL
            REFERENCES host_answers(answer_id), version INTEGER NOT NULL,
        base_draft_id TEXT, edit_index INTEGER, delete_count INTEGER, edit_insert TEXT,
        request_id TEXT NOT NULL UNIQUE, receipt_id TEXT NOT NULL,
        UNIQUE (question_id, version)
    )''')
    db.execute('''CREATE TABLE IF NOT EXISTS clause_identities (
        clause_uid TEXT PRIMARY KEY, question_id TEXT NOT NULL, text TEXT NOT NULL,
        origin_draft_id TEXT NOT NULL, origin_index INTEGER NOT NULL
    )''')
    db.execute('''CREATE TABLE IF NOT EXISTS draft_clauses (
        draft_id TEXT NOT NULL REFERENCES clause_drafts(draft_id),
        clause_uid TEXT NOT NULL REFERENCES clause_identities(clause_uid),
        position INTEGER NOT NULL, PRIMARY KEY (draft_id, position),
        UNIQUE (draft_id, clause_uid)
    )''')


def db_clause_rows(db, draft_id):
    return db.execute('''SELECT m.clause_uid, m.draft_id, i.question_id, m.position,
        i.text, i.origin_draft_id, i.origin_index
        FROM draft_clauses m JOIN clause_identities i ON i.clause_uid = m.clause_uid
        WHERE m.draft_id = ? ORDER BY m.position''', (draft_id,))


def get_draft(db, draft_id):
    row = db.execute('SELECT * FROM clause_drafts WHERE draft_id = ?', (draft_id,)).fetchone()
    if row is None:
        return None
    clauses = [dict(item) for item in db_clause_rows(db, draft_id)]
    return ClauseDraft(row['draft_id'], row['session_id'], row['question_id'], row['answer_id'],
                       row['version'], row['base_draft_id'], row['edit_index'] or 0,
                       row['delete_count'] if row['delete_count'] is not None else 0,
                       row['request_id'], row['receipt_id'], clauses)


def current_draft(db, session_id, question_id):
    row = db.execute('''SELECT draft_id FROM clause_drafts
        WHERE session_id = ? AND question_id = ? ORDER BY version DESC LIMIT 1''',
                     (session_id, question_id)).fetchone()
    return get_draft(db, row['draft_id']) if row is not None else None


def has_clause_answer(db, session_id, question_id):
    row = db.execute('''SELECT 1 FROM clause_drafts
        WHERE session_id = ? AND question_id = ? LIMIT 1''', (session_id, question_id)).fetchone()
    return row is not None


def find_edit_receipt(db, request_id):
    row = db.execute('SELECT * FROM clause_drafts WHERE request_id = ? AND base_draft_id IS NOT NULL',
                     (request_id,)).fetchone()
    if row is None:
        return None
    return get_draft(db, row['draft_id'])


def _new_uid():
    return 'C:' + uuid.uuid4().hex


def _insert_clauses(db, draft, clauses):
    for clause in clauses:
        db.execute('''INSERT OR IGNORE INTO clause_identities
            (clause_uid, question_id, text, origin_draft_id, origin_index)
            VALUES (?, ?, ?, ?, ?)''',
                   (clause['clause_uid'], draft.question_id, clause['text'],
                    clause['origin_draft_id'], clause['origin_index']))
        db.execute('INSERT INTO draft_clauses (draft_id, clause_uid, position) VALUES (?, ?, ?)',
                   (draft.draft_id, clause['clause_uid'], clause['position']))


def create_initial_draft(db, session_id, question_id, answer_id, request_id, texts):
    get_question(db, session_id, question_id)
    draft_id = f'{answer_id}/D1'
    receipt_id = 'answer:' + request_id
    draft = ClauseDraft(draft_id, session_id, question_id, answer_id, 1, None, 0, 0,
                        request_id, receipt_id, [])
    db.execute('''INSERT INTO clause_drafts
        (draft_id, session_id, question_id, answer_id, version, base_draft_id, edit_index,
         delete_count, request_id, receipt_id) VALUES (?, ?, ?, ?, ?, NULL, NULL, NULL, ?, ?)''',
               (draft_id, session_id, question_id, answer_id, 1, request_id, receipt_id))
    clauses = [{'clause_uid': _new_uid(), 'draft_id': draft_id, 'question_id': question_id,
                'position': index, 'text': text, 'origin_draft_id': draft_id, 'origin_index': index}
               for index, text in enumerate(texts)]
    _insert_clauses(db, draft, clauses)
    draft = ClauseDraft(draft_id, session_id, question_id, answer_id, 1, None, 0, 0,
                        request_id, receipt_id, clauses)
    return draft


def apply_edit(db, session_id, question_id, base_draft_id, index, delete_count, insert, request_id):
    base = get_draft(db, base_draft_id)
    if base is None:
        raise ApiError(404, 'unknown_draft')
    if (base.session_id, base.question_id) != (session_id, question_id):
        raise ApiError(409, 'wrong_source')
    if current_draft(db, session_id, question_id).draft_id != base_draft_id:
        raise ApiError(409, 'stale_draft')
    if index > len(base.clauses) or index + delete_count > len(base.clauses):
        raise ApiError(409, 'edit_out_of_range')
    retained = [dict(clause) for clause in base.clauses]
    del retained[index:index + delete_count]
    new_clauses = [{'clause_uid': _new_uid(), 'question_id': question_id,
                    'position': index + offset, 'text': text,
                    'origin_draft_id': base_draft_id, 'origin_index': index + offset}
                   for offset, text in enumerate(insert)]
    resulting = retained[:index] + new_clauses + retained[index:]
    if not resulting:
        raise ApiError(409, 'empty_draft')
    version = base.version + 1
    draft_id = f'{base.answer_id}/D{version}'
    receipt_id = 'answer-edit:' + request_id
    for position, clause in enumerate(resulting):
        clause['position'] = position
        clause['draft_id'] = draft_id
    db.execute('''INSERT INTO clause_drafts
        (draft_id, session_id, question_id, answer_id, version, base_draft_id, edit_index,
         delete_count, edit_insert, request_id, receipt_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
               (draft_id, session_id, question_id, base.answer_id, version, base_draft_id,
                index, delete_count, json.dumps(insert, ensure_ascii=False), request_id, receipt_id))
    _insert_clauses(db, ClauseDraft(draft_id, session_id, question_id, base.answer_id, version,
                                    base_draft_id, index, delete_count, request_id, receipt_id, []),
                    resulting)
    return get_draft(db, draft_id)


def submit_clause_edit(db, session_id, question_id, base_draft_id, index, delete_count, insert, request_id):
    with host_transaction(db):
        row = db.execute('SELECT * FROM clause_drafts WHERE request_id = ? AND base_draft_id IS NOT NULL',
                         (request_id,)).fetchone()
        if row is not None:
            existing = get_draft(db, row['draft_id'])
            same_request((existing.session_id, existing.question_id, existing.base_draft_id,
                          existing.index, existing.delete_count, json.loads(row['edit_insert'])),
                         (session_id, question_id, base_draft_id, index, delete_count, insert))
            return existing
        return apply_edit(db, session_id, question_id, base_draft_id, index, delete_count, insert,
                          request_id)


def draft_payload(draft):
    return {
        'draft_id': draft.draft_id,
        'session_id': draft.session_id,
        'question_id': draft.question_id,
        'answer_id': draft.answer_id,
        'version': draft.version,
        'base_draft_id': draft.base_draft_id,
        'index': draft.index,
        'delete_count': draft.delete_count,
        'request_id': draft.request_id,
        'receipt_id': draft.receipt_id,
        'clauses': draft.clauses,
    }
