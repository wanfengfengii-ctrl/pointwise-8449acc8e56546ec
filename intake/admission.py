from host.store import host_transaction
from intake.questions import add_question
from intake.receipts import find_intake_receipt, store_intake_receipt
from intake.session import get_session
from wire import ApiError, payload


def admit_question(db, session_id, request_id, question):
    parameters = [session_id, question]
    with host_transaction(db):
        old = find_intake_receipt(db, 'ask', request_id, parameters)
        if old is not None:
            return old.result
        if not get_session(db, session_id).intake_open:
            raise ApiError(409, 'intake_closed')
        accepted = add_question(db, session_id, question)
        result = {'question': payload(accepted), 'receipt_id': 'ask:' + request_id}
        store_intake_receipt(db, 'ask', request_id, parameters, result)
        return result
