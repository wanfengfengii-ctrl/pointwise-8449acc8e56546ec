from reading.article import make_reader_article


def articles_after(session_id, publications, position):
    ordered = sorted(publications, key=lambda publication: publication['publish_seq'])
    return [make_reader_article(session_id, publication) for publication in ordered
            if publication['publish_seq'] > position]
