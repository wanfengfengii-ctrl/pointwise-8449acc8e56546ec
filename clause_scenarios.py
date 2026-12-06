import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from time import monotonic, sleep
from unittest.mock import patch

from tests.support import ControllableHost, ControllableTranslation, ServiceTest
from wire import ApiError, encode, post


def outcome(send):
    try:
        return send()
    except ApiError as error:
        return error.status, {"error": error.code}


def settle(send):
    deadline = monotonic() + 10
    while True:
        status, body = outcome(send)
        if status != 202 or monotonic() >= deadline:
            return status, body
        sleep(0.02)


class FrozenComparison(ServiceTest):
    def test_original_answer_is_immutable_and_remains_publishable(self):
        session = self.open()["session"]["session_id"]
        question = self.ask(session, "q", "怎么签到")["question"]
        source = self.answer(question, "a", "入口。请签到。")["answer"]
        self.failure(409, "already_answered", self.answer, question, "a2", "入口。先领表。入口。请签到。")
        item = self.publish(source, "p", "Entrance. Please sign in.")
        self.assertEqual(item["entry"]["original"], "入口。请签到。")
        self.assertEqual(self.h("/feed", session_id=session, reader_id="guest")["entries"], [item])
        print(encode({"v1": "immutable_answer", "entry": item["entry"]}))


class ClauseReviews(ServiceTest):
    def host_response(self, path, **data):
        return post(self.desks.host_url, path, data, with_status=True)

    def translation_response(self, path, **data):
        return post(self.desks.translation_url, path, data, with_status=True)

    def completed(self, send):
        status, body = settle(send)
        self.assertEqual(status, 200, body)
        return body

    def lost_success(self, handler, path, send):
        original = handler.respond
        lost = Event()

        def respond(request, status, body):
            if request.path == path and status == 200 and not lost.is_set():
                lost.set()
                request.close_connection = True
                return
            original(request, status, body)

        with patch.object(handler, "respond", respond):
            self.assertEqual(settle(send)[0], 503)
        self.assertTrue(lost.is_set())

    def prepare(self):
        session = self.open()["session"]["session_id"]
        question = self.ask(session, "q", "怎么签到")["question"]
        self.topic = {"session_id": session, "question_id": question["question_id"]}
        self.reader = {"session_id": session, "reader_id": "guest"}
        self.initial = self.completed(lambda: self.host_response(
            "/answer", **self.topic, request_id="a", turn=1, clauses=["入口", "请签到"]))

    def review(self, draft, index, label, translation):
        return self.completed(lambda: self.translation_response(
            "/review-clause", **self.topic, request_id=label, draft_id=draft["draft_id"],
            index=index, translation=translation))["review_id"]

    def insert_prefix(self):
        return self.host_response("/answer-edit", **self.topic, request_id="expand",
                                  draft_id=self.initial["draft_id"], index=0, delete_count=0,
                                  insert=["入口", "先领表"])

    def issue(self, request_id, *reviews):
        return self.translation_response("/publish", **self.topic, request_id=request_id, review_ids=list(reviews))

    def test_retained_reviews_and_same_text_replacement(self):
        self.prepare()
        old_entrance = self.review(self.initial, 0, "old-door", "Lobby entrance")
        self.lost_success(ControllableHost, "/answer-edit", self.insert_prefix)
        self.desks.reopen()
        edited = self.completed(self.insert_prefix)
        old_sign_in = self.review(self.initial, 1, "sign-in", "Please sign in")
        old_form = self.review(edited, 1, "old-form", "Take a form")
        self.assertEqual(settle(lambda: self.issue("short", old_entrance, old_sign_in, old_form))[0], 409)
        self.assertEqual(outcome(lambda: self.host_response("/article", **self.topic))[0], 404)
        self.assertEqual(self.h("/feed", **self.reader)["entries"], [])
        self.assertEqual(self.h("/close", session_id=self.topic["session_id"], request_id="close")["status"],
                         "pending")
        new_entrance = self.review(edited, 0, "new-door", "Street entrance")
        replaced = self.completed(lambda: self.host_response(
            "/answer-edit", **self.topic, request_id="replace", draft_id=edited["draft_id"],
            index=1, delete_count=1, insert=["先领表"]))
        self.assertEqual(settle(lambda: self.issue("stale", old_entrance, old_sign_in,
                                                  new_entrance, old_form))[0], 409)
        form = self.review(replaced, 1, "form", "Collect a form first")
        item = self.completed(lambda: self.issue("final", old_sign_in, form, old_entrance, new_entrance))
        expected = [
            {"original": "入口", "translation": "Street entrance", "draft_id": edited["draft_id"],
             "index": 0, "review_id": new_entrance},
            {"original": "先领表", "translation": "Collect a form first", "draft_id": replaced["draft_id"],
             "index": 1, "review_id": form},
            {"original": "入口", "translation": "Lobby entrance", "draft_id": self.initial["draft_id"],
             "index": 0, "review_id": old_entrance},
            {"original": "请签到", "translation": "Please sign in", "draft_id": self.initial["draft_id"],
             "index": 1, "review_id": old_sign_in},
        ]
        actual = [{key: row[key] for key in expected[0]} for row in item["entry"]["clauses"]]
        self.assertEqual(actual, expected)
        self.assertEqual(item["entry"]["original"], "\n".join(row["original"] for row in expected))
        self.assertEqual(item["entry"]["translation"], "\n".join(row["translation"] for row in expected))
        self.assertEqual(self.completed(self.insert_prefix), edited)
        self.assertEqual(self.h("/feed", **self.reader)["entries"], [item])
        close = self.h("/close", session_id=self.topic["session_id"], request_id="close")
        self.assertEqual(close["booklet"]["entries"], [item])
        self.desks.reopen()
        self.assertEqual(self.h("/booklet", request_id="close"), close)
        print(encode({"case": "mixed_review_origins", "entry": item["entry"]}))

    def first_reviews(self):
        return (self.review(self.initial, 0, "door", "Lobby entrance"),
                self.review(self.initial, 1, "sign-in", "Please sign in"))

    def test_publication_wins_despite_lost_reply(self):
        self.prepare()
        reviews = self.first_reviews()
        send = lambda: self.issue("final", *reviews)
        self.lost_success(ControllableTranslation, "/publish", send)
        self.desks.reopen()
        self.assertEqual(settle(self.insert_prefix)[0], 409)
        item = self.completed(send)
        self.assertEqual(self.completed(send), item)
        self.assertEqual(settle(lambda: self.issue("final", reviews[0]))[0], 409)
        self.assertEqual(self.h("/feed", **self.reader)["entries"], [item])

    def test_competing_requests_recover_across_disconnection(self):
        self.prepare()
        reviews = self.first_reviews()
        publish = lambda: self.issue("final", *reviews)
        with patch.object(self.desks.host, "peer", ""), patch.object(self.desks.translation, "peer", ""):
            with ThreadPoolExecutor(max_workers=2) as workers:
                edit_result = workers.submit(outcome, self.insert_prefix)
                publish_result = workers.submit(outcome, publish)
                interrupted = [edit_result.result()[0], publish_result.result()[0]]
        self.assertIn(202, interrupted)
        self.assertLessEqual(interrupted.count(200), 1)
        self.desks.reopen()
        with ThreadPoolExecutor(max_workers=2) as workers:
            edit_result = workers.submit(settle, self.insert_prefix)
            publish_result = workers.submit(settle, publish)
            edit_status, edited = edit_result.result()
            publication_status, publication = publish_result.result()
        self.assertIn((edit_status, publication_status), [(200, 409), (409, 200)])
        entries = self.h("/feed", **self.reader)["entries"]
        if edit_status == 200:
            self.assertEqual(entries, [])
            self.assertEqual(self.completed(self.insert_prefix), edited)
        else:
            self.assertEqual(entries, [publication])
            self.assertEqual(self.completed(publish), publication)


if __name__ == "__main__":
    modes = {"baseline": FrozenComparison, "feature": ClauseReviews}
    if len(sys.argv) != 2 or sys.argv[1] not in modes:
        raise SystemExit("usage: python3 -B clause_scenarios.py baseline|feature")
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(modes[sys.argv[1]])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.wasSuccessful() else 1)
