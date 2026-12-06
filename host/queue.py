from dataclasses import dataclass

from host.answers import list_question_answers
from host.clarifications import get_accepted_clarification
from intake.questions import list_accepted_questions
from intake.session import get_session


@dataclass(frozen=True)
class WorkItem:
    session_id: str
    question_id: str
    accepted_seq: int
    question: str
    turn: int
    answer_id: str
    clarification_id: str | None
    clarification: str | None


def list_ready_work(db, session_id):
    get_session(db, session_id)
    work = []
    for question in list_accepted_questions(db, session_id):
        answers = list_question_answers(db, session_id, question.question_id)
        clarification = None
        if answers:
            if len(answers) == 2:
                continue
            clarification = get_accepted_clarification(db, session_id, question.question_id)
            if clarification is None:
                continue
        turn = 2 if clarification else 1
        work.append(WorkItem(session_id, question.question_id, question.accepted_seq,
                             question.question, turn, f'{question.question_id}/A{turn}',
                             clarification.clarification_id if clarification else None,
                             clarification.text if clarification else None))
    return work


def next_work(db, session_id):
    return next(iter(list_ready_work(db, session_id)), None)
