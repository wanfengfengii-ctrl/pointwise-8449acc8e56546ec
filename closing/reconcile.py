from dataclasses import dataclass

from wire import ApiError


@dataclass(frozen=True)
class Reconciliation:
    missing_question_ids: list[str]
    publications: list[dict]


def reconcile_session(session_id, accepted, publications):
    accepted_ids = {question.question_id for question in accepted}
    by_question = {}
    sequences = set()
    for item in publications:
        question_id = item['question_id']
        sequence = item['publish_seq']
        if (item['session_id'] != session_id or question_id not in accepted_ids
                or question_id in by_question or sequence in sequences
                or type(sequence) is not int or sequence < 1):
            raise ApiError(502, 'invalid_publication_set')
        by_question[question_id] = item
        sequences.add(sequence)
    missing = [question.question_id for question in accepted if question.question_id not in by_question]
    return Reconciliation(missing, list(by_question.values()))
