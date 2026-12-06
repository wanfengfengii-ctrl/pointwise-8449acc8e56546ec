from closing.booklet import load_booklet
from closing.issue import CloseResult, find_successful_close


def _lookup(booklet):
    if booklet is None:
        return CloseResult('not_issued', None)
    return CloseResult('issued', booklet)


def get_booklet_by_number(db, booklet_number):
    return _lookup(load_booklet(db, booklet_number))


def get_booklet_by_close_request(db, request_id):
    return _lookup(find_successful_close(db, request_id))
