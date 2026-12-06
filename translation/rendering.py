from dataclasses import dataclass

from translation.inbox import ReceivedAnswer


@dataclass(frozen=True)
class SourceReference:
    kind: str
    id: str


@dataclass(frozen=True)
class BilingualEntry:
    question: str
    original: str
    translation: str
    source_language: str
    target_language: str
    sources: list[SourceReference]


def _render(original, adopted, translated, sources):
    return BilingualEntry(original.question, adopted.text, translated,
                          original.source_language, original.target_language, sources)


def _original_sources(original):
    return [SourceReference('question', original.question_id),
            SourceReference('answer', original.answer_id)]


def render_direct(original: ReceivedAnswer, translated: str):
    return _render(original, original, translated, _original_sources(original))


def render_clarified(original: ReceivedAnswer, reply: ReceivedAnswer, translated: str):
    sources = _original_sources(original) + [SourceReference('reply', reply.answer_id)]
    return _render(original, reply, translated, sources)
