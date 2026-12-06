import json
from dataclasses import dataclass

from translation.clarifications import get_clarification
from translation.inbox import get_received_answer, list_received_answers
from translation.rendering import BilingualEntry, SourceReference, render_clarified, render_direct
from translation.store import translation_transaction
from wire import ApiError, encode, payload, same_request


@dataclass(frozen=True)
class Publication:
    session_id: str
    question_id: str
    publish_seq: int
    publication_id: str
    entry: BilingualEntry
    receipt_id: str


def install_publications(db):
    db.execute('''CREATE TABLE IF NOT EXISTS publications (
        session_id TEXT NOT NULL, question_id TEXT PRIMARY KEY,
        publish_seq INTEGER NOT NULL, publication_id TEXT NOT NULL UNIQUE,
        entry TEXT NOT NULL, receipt_id TEXT NOT NULL, request_id TEXT NOT NULL UNIQUE,
        answer_id TEXT NOT NULL REFERENCES received_answers(answer_id),
        UNIQUE (session_id, publish_seq)
    )''')


def _publication(row):
    entry = json.loads(row['entry'])
    entry['sources'] = [SourceReference(**source) for source in entry['sources']]
    return Publication(row['session_id'], row['question_id'], row['publish_seq'],
                       row['publication_id'], BilingualEntry(**entry), row['receipt_id'])


def find_publication(db, session_id, question_id):
    row = db.execute('SELECT * FROM publications WHERE session_id = ? AND question_id = ?',
                     (session_id, question_id)).fetchone()
    return _publication(row) if row is not None else None


def list_publications(db, session_id):
    rows = db.execute('SELECT * FROM publications WHERE session_id = ? ORDER BY publish_seq', (session_id,))
    return [_publication(row) for row in rows]


def _render_selected(db, session_id, question_id, answer_id, translated):
    selected = get_received_answer(db, answer_id)
    if selected is not None and (selected.session_id, selected.question_id) != (session_id, question_id):
        raise ApiError(409, 'wrong_source')
    answers = list_received_answers(db, session_id, question_id)
    if not answers:
        raise ApiError(404, 'unknown_answer')
    original = answers[0]
    clarification = get_clarification(db, session_id, question_id)
    if clarification is None:
        if selected != original:
            raise ApiError(409, 'wrong_source')
        return render_direct(original, translated)
    if len(answers) == 1:
        raise ApiError(409, 'awaiting_reply')
    reply = answers[1]
    if (selected != reply or reply.clarification_id != clarification.clarification_id
            or original.answer_id != clarification.original_answer_id):
        raise ApiError(409, 'wrong_source')
    return render_clarified(original, reply, translated)


def publish_answer(db, session_id, question_id, answer_id, request_id, translated):
    with translation_transaction(db):
        from translation.clause_drafts import has_received_draft
        if has_received_draft(db, session_id, question_id):
            raise ApiError(409, 'wrong_source')
        old = db.execute('SELECT * FROM publications WHERE request_id = ?', (request_id,)).fetchone()
        if old is not None:
            publication = _publication(old)
            same_request((old['session_id'], old['question_id'], old['answer_id'], publication.entry.translation),
                         (session_id, question_id, answer_id, translated))
            return publication
        if find_publication(db, session_id, question_id) is not None:
            raise ApiError(409, 'already_published')
        entry = _render_selected(db, session_id, question_id, answer_id, translated)
        seq = db.execute('SELECT COALESCE(MAX(publish_seq), 0) + 1 FROM publications WHERE session_id = ?',
                         (session_id,)).fetchone()[0]
        publication = Publication(session_id, question_id, seq, f'{session_id}/P{seq}',
                                  entry, 'publish:' + request_id)
        db.execute('INSERT INTO publications VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                   (session_id, question_id, seq, publication.publication_id,
                    encode(payload(entry)), publication.receipt_id, request_id, answer_id))
        return publication


def list_ready_publications(db, session_id):
    rows = db.execute('''SELECT a.question_id, a.answer_id, a.turn FROM received_answers a
        LEFT JOIN translation_clarifications c ON c.question_id = a.question_id
        LEFT JOIN publications p ON p.question_id = a.question_id
        LEFT JOIN received_drafts d ON d.question_id = a.question_id
        LEFT JOIN clause_publications cp ON cp.question_id = a.question_id
        WHERE a.session_id = ? AND p.question_id IS NULL AND d.question_id IS NULL
          AND cp.question_id IS NULL
          AND ((a.turn = 1 AND c.clarification_id IS NULL)
               OR (a.turn = 2 AND a.clarification_id = c.clarification_id))
        ORDER BY a.question_id''', (session_id,))
    return [dict(row) for row in rows]


def list_all_publication_payloads(db, session_id):
    whole = []
    for publication in list_publications(db, session_id):
        whole.append({
            'session_id': publication.session_id,
            'question_id': publication.question_id,
            'publish_seq': publication.publish_seq,
            'publication_id': publication.publication_id,
            'entry': payload(publication.entry),
            'receipt_id': publication.receipt_id,
        })
    from translation.clause_publication import list_clause_publications
    clause = [{'session_id': item.session_id, 'question_id': item.question_id,
               'publish_seq': item.publish_seq, 'publication_id': item.publication_id,
               'entry': item.entry, 'receipt_id': item.receipt_id}
              for item in list_clause_publications(db, session_id)]
    return sorted(whole + clause, key=lambda item: item['publish_seq'])


def find_any_publication(db, session_id, question_id):
    publication = find_publication(db, session_id, question_id)
    if publication is not None:
        return {
            'session_id': publication.session_id,
            'question_id': publication.question_id,
            'publish_seq': publication.publish_seq,
            'publication_id': publication.publication_id,
            'entry': payload(publication.entry),
            'receipt_id': publication.receipt_id,
        }
    from translation.clause_publication import find_clause_publication
    clause = find_clause_publication(db, session_id, question_id)
    if clause is None:
        return None
    return {'session_id': clause.session_id, 'question_id': clause.question_id,
            'publish_seq': clause.publish_seq, 'publication_id': clause.publication_id,
            'entry': clause.entry, 'receipt_id': clause.receipt_id}
