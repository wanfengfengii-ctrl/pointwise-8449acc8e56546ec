import uuid
from dataclasses import dataclass

from translation.clause_drafts import get_received_draft
from translation.store import translation_transaction
from wire import ApiError, same_request


@dataclass(frozen=True)
class ClauseReview:
    review_id: str
    session_id: str
    question_id: str
    draft_id: str
    index: int
    clause_uid: str
    translation: str
    request_id: str
    receipt_id: str


def install_clause_reviews(db):
    db.execute('''CREATE TABLE IF NOT EXISTS clause_reviews (
        review_id TEXT PRIMARY KEY, session_id TEXT NOT NULL, question_id TEXT NOT NULL,
        draft_id TEXT NOT NULL REFERENCES received_drafts(draft_id),
        clause_index INTEGER NOT NULL, clause_uid TEXT NOT NULL,
        translation TEXT NOT NULL, request_id TEXT NOT NULL UNIQUE, receipt_id TEXT NOT NULL
    )''')


def get_review(db, review_id):
    row = db.execute('SELECT * FROM clause_reviews WHERE review_id = ?', (review_id,)).fetchone()
    if row is None:
        return None
    return ClauseReview(row['review_id'], row['session_id'], row['question_id'], row['draft_id'],
                        row['clause_index'], row['clause_uid'], row['translation'],
                        row['request_id'], row['receipt_id'])


def register_review(db, session_id, question_id, draft_id, index, translation, request_id):
    with translation_transaction(db):
        old = db.execute('SELECT * FROM clause_reviews WHERE request_id = ?',
                         (request_id,)).fetchone()
        if old is not None:
            same_request((old['session_id'], old['question_id'], old['draft_id'],
                          old['clause_index'], old['translation']),
                         (session_id, question_id, draft_id, index, translation))
            return ClauseReview(old['review_id'], old['session_id'], old['question_id'],
                                old['draft_id'], old['clause_index'], old['clause_uid'],
                                old['translation'], old['request_id'], old['receipt_id'])
        draft = get_received_draft(db, draft_id)
        if draft is None:
            raise ApiError(404, 'unknown_draft')
        if (draft.session_id, draft.question_id) != (session_id, question_id):
            raise ApiError(409, 'wrong_source')
        if index >= len(draft.clauses):
            raise ApiError(409, 'review_out_of_range')
        clause = draft.clauses[index]
        review_id = f'{draft_id}/R{index}:{uuid.uuid4().hex[:8]}'
        receipt_id = 'review-clause:' + request_id
        db.execute('''INSERT INTO clause_reviews
            (review_id, session_id, question_id, draft_id, clause_index, clause_uid,
             translation, request_id, receipt_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                   (review_id, session_id, question_id, draft_id, index, clause['clause_uid'],
                    translation, request_id, receipt_id))
        return ClauseReview(review_id, session_id, question_id, draft_id, index,
                            clause['clause_uid'], translation, request_id, receipt_id)
