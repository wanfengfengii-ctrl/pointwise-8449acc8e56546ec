import json
from dataclasses import dataclass

from translation.clause_drafts import current_received_draft
from translation.reviews import get_review
from translation.store import translation_transaction
from wire import ApiError, encode, same_request


@dataclass(frozen=True)
class ClausePublication:
    session_id: str
    question_id: str
    publish_seq: int
    publication_id: str
    entry: dict
    receipt_id: str


def install_clause_publications(db):
    db.execute('''CREATE TABLE IF NOT EXISTS clause_publications (
        session_id TEXT NOT NULL, question_id TEXT PRIMARY KEY,
        publish_seq INTEGER NOT NULL, publication_id TEXT NOT NULL UNIQUE,
        entry TEXT NOT NULL, receipt_id TEXT NOT NULL, request_id TEXT NOT NULL UNIQUE,
        draft_id TEXT NOT NULL, UNIQUE (session_id, publish_seq)
    )''')


def find_clause_publication(db, session_id, question_id):
    row = db.execute('''SELECT * FROM clause_publications
        WHERE session_id = ? AND question_id = ?''', (session_id, question_id)).fetchone()
    if row is None:
        return None
    return ClausePublication(row['session_id'], row['question_id'], row['publish_seq'],
                             row['publication_id'], json.loads(row['entry']), row['receipt_id'])


def list_clause_publications(db, session_id):
    rows = db.execute('SELECT * FROM clause_publications WHERE session_id = ? ORDER BY publish_seq',
                      (session_id,))
    return [ClausePublication(row['session_id'], row['question_id'], row['publish_seq'],
                              row['publication_id'], json.loads(row['entry']), row['receipt_id'])
            for row in rows]


def next_publish_seq(db, session_id):
    whole = db.execute('SELECT COALESCE(MAX(publish_seq), 0) FROM publications WHERE session_id = ?',
                       (session_id,)).fetchone()[0]
    clause = db.execute('SELECT COALESCE(MAX(publish_seq), 0) FROM clause_publications WHERE session_id = ?',
                        (session_id,)).fetchone()[0]
    return max(whole, clause) + 1


def _validate_review_ids(review_ids):
    if not isinstance(review_ids, list) or not review_ids:
        raise ApiError(400, 'invalid_review_ids')
    if any(not isinstance(item, str) or not item.strip() for item in review_ids):
        raise ApiError(400, 'invalid_review_ids')
    if len(set(review_ids)) != len(review_ids):
        raise ApiError(409, 'duplicate_review')


def publish_clause_answer(db, session_id, question_id, review_ids, request_id, host_current_draft=None):
    _validate_review_ids(review_ids)
    with translation_transaction(db):
        old = db.execute('SELECT * FROM clause_publications WHERE request_id = ?',
                         (request_id,)).fetchone()
        if old is not None:
            publication = find_clause_publication(db, session_id, question_id)
            stored_identity = sorted(clause['review_id'] for clause in json.loads(old['entry'])['clauses'])
            same_request((old['session_id'], old['question_id'], stored_identity),
                         (session_id, question_id, sorted(review_ids)))
            return publication
        if find_clause_publication(db, session_id, question_id) is not None:
            raise ApiError(409, 'already_published')
        reviews = []
        for review_id in review_ids:
            review = get_review(db, review_id)
            if review is None:
                raise ApiError(404, 'unknown_review')
            if (review.session_id, review.question_id) != (session_id, question_id):
                raise ApiError(409, 'wrong_source')
            reviews.append(review)
        current = current_received_draft(db, session_id, question_id)
        if current is None:
            raise ApiError(202, 'handoff_pending')
        if host_current_draft is not None:
            host_draft_id = host_current_draft(session_id, question_id)
            if host_draft_id is not None and host_draft_id != current.draft_id:
                raise ApiError(409, 'stale_draft')
        selected = {}
        for review in reviews:
            matching = [clause for clause in current.clauses if clause['clause_uid'] == review.clause_uid]
            if not matching:
                raise ApiError(409, 'review_mismatch')
            if review.clause_uid in selected:
                raise ApiError(409, 'review_mismatch')
            selected[review.clause_uid] = review
        if len(selected) != len(current.clauses):
            raise ApiError(409, 'review_mismatch')
        clauses = []
        for clause in current.clauses:
            review = selected[clause['clause_uid']]
            clauses.append({
                'original': clause['text'],
                'translation': review.translation,
                'draft_id': review.draft_id,
                'index': review.index,
                'review_id': review.review_id,
            })
        entry = {
            'question': None,
            'original': '\n'.join(clause['original'] for clause in clauses),
            'translation': '\n'.join(clause['translation'] for clause in clauses),
            'source_language': None,
            'target_language': None,
            'sources': [{'kind': 'question', 'id': question_id},
                        {'kind': 'answer', 'id': current.answer_id}],
            'clauses': clauses,
        }
        received = db.execute('''SELECT question, source_language, target_language
            FROM received_answers WHERE answer_id = ?''', (current.answer_id,)).fetchone()
        if received is not None:
            entry['question'] = received['question']
            entry['source_language'] = received['source_language']
            entry['target_language'] = received['target_language']
        else:
            entry['question'] = question_id
        seq = next_publish_seq(db, session_id)
        publication_id = f'{session_id}/P{seq}'
        receipt_id = 'publish:' + request_id
        publication = ClausePublication(session_id, question_id, seq, publication_id, entry,
                                        receipt_id)
        db.execute('''INSERT INTO clause_publications
            (session_id, question_id, publish_seq, publication_id, entry, receipt_id,
             request_id, draft_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?)''',
                   (session_id, question_id, seq, publication_id, encode(entry), receipt_id,
                    request_id, current.draft_id))
        return publication
