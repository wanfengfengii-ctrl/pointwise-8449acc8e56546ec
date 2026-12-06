from dataclasses import dataclass

from wire import ApiError


@dataclass(frozen=True)
class ReaderArticle:
    session_id: str
    question_id: str
    publish_seq: int
    publication_id: str
    entry: dict
    receipt_id: str


def make_reader_article(session_id, publication):
    if publication['session_id'] != session_id:
        raise ApiError(502, 'foreign_publication')
    return ReaderArticle(**{field: publication[field] for field in ReaderArticle.__dataclass_fields__})
