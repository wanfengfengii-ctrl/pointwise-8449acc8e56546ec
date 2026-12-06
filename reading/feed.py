from dataclasses import dataclass

from intake.session import get_session
from reading.article import ReaderArticle
from reading.cursors import confirm_position, get_cursor
from reading.resume import articles_after


@dataclass(frozen=True)
class FeedResult:
    session_id: str
    reader_id: str
    position: int
    entries: list[ReaderArticle]


def read_feed(db, session_id, reader_id, confirm, publications_for):
    get_session(db, session_id)
    publications = publications_for(session_id)
    if confirm is None:
        cursor = get_cursor(db, session_id, reader_id)
    else:
        cursor = confirm_position(db, session_id, reader_id, confirm, publications)
    return FeedResult(session_id, reader_id, cursor.position,
                      articles_after(session_id, publications, cursor.position))
