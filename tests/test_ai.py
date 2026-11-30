import json
import unittest
from unittest import mock

import helpers  # noqa: F401
import ai

LISTING = {"models": [
    {"name": "models/gemini-2.5-flash", "supportedGenerationMethods": ["generateContent"]},
    {"name": "models/gemini-3.5-flash-lite", "supportedGenerationMethods": ["generateContent"]},
    {"name": "models/gemini-3.8-flash", "supportedGenerationMethods": ["generateContent", "countTokens"]},
    {"name": "models/gemini-3.9-flash-preview-11-2026", "supportedGenerationMethods": ["generateContent"]},
    {"name": "models/gemini-3.8-flash-image", "supportedGenerationMethods": ["generateContent"]},
    {"name": "models/gemini-3.8-flash-live", "supportedGenerationMethods": ["bidiGenerateContent"]},
    {"name": "models/gemini-3.8-flash-tts", "supportedGenerationMethods": ["generateContent"]},
    {"name": "models/text-embedding-004", "supportedGenerationMethods": ["embedContent"]},
    {"name": "models/gemma-4-27b", "supportedGenerationMethods": ["generateContent"]},
    {"name": "models/gemini-2.0-flash-exp", "supportedGenerationMethods": ["generateContent"]},
]}

GOOD = {"is_question_paper": True, "exam_text": "ESE", "course_code": "BTITPC07IT3T"}


def reply(obj, fence=False):
    text = json.dumps(obj)
    if fence:
        text = "```json\n" + text + "\n```"
    return {"candidates": [{"content": {"parts": [{"text": text}]}}]}


class Resp:
    def __init__(self, status=200, body=None):
        self.status_code = status
        self._body = body if body is not None else {}

    def json(self):
        return self._body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


class Picking(unittest.TestCase):
    def test_starts_with_the_newest_lite_flash_and_skips_unusable(self):
        picked = ai.pick_models(LISTING)
        self.assertIn("lite", picked[0])                      # lite models are the fastest and least overloaded
        self.assertTrue(any(m.endswith("3.8-flash") for m in picked))   # the full models stay as back-up
        for bad in ("image", "live", "tts", "embedding", "gemma", "exp"):
            self.assertFalse(any(bad in m for m in picked), bad)
        self.assertEqual(len(picked), 4)
        self.assertTrue(any("lite" in m for m in picked))     # lite models have the most free quota

    def test_a_model_out_of_quota_is_skipped_and_the_next_one_is_used(self):
        ai._COOL.clear()
        ai._MODEL_CACHE.update(at=0.0, models=[])
        calls = []

        def fake_post(url, **kw):
            calls.append(url)
            first_model = ai.pick_models(LISTING)[0].split("/")[-1] + ":"
            return Resp(429, {"error": {"message": "quota"}}) if first_model in url else Resp(200, reply(GOOD))
        with mock.patch("ai.requests.get", return_value=Resp(200, LISTING)), mock.patch("ai.requests.post", side_effect=fake_post):
            self.assertEqual(ai.extract([b"x"], "KEY"), GOOD)
            self.assertEqual(len(calls), 2)
            calls.clear()
            ai.extract([b"x"], "KEY")                 # the first model is now resting
            self.assertEqual(len(calls), 1)
            self.assertNotIn(ai.pick_models(LISTING)[0].split("/")[-1] + ":", calls[0])
        ai._COOL.clear()

    def test_empty_listing(self):
        self.assertEqual(ai.pick_models({}), [])


class Parsing(unittest.TestCase):
    def test_plain_and_fenced_json(self):
        self.assertEqual(ai.parse_reply(reply(GOOD)), GOOD)
        self.assertEqual(ai.parse_reply(reply(GOOD, fence=True)), GOOD)

    def test_garbage_raises(self):
        for bad in ({}, {"candidates": []}, {"candidates": [{"content": {"parts": [{"text": "no json"}]}}]},
                    {"candidates": [{"content": {"parts": [{"text": "[1,2]"}]}}]}, {"candidates": [{"finishReason": "SAFETY"}]}):
            with self.assertRaises(Exception):
                ai.parse_reply(bad)


class Extract(unittest.TestCase):
    def setUp(self):
        ai._MODEL_CACHE.update(at=0.0, models=[])
        ai._COOL.clear()

    def test_no_key(self):
        with self.assertRaises(ai.AIUnavailable):
            ai.extract([b"x"], "")

    def test_happy_path_sends_images_and_key_header(self):
        with mock.patch("ai.requests.get", return_value=Resp(200, LISTING)), \
             mock.patch("ai.requests.post", return_value=Resp(200, reply(GOOD))) as post:
            out = ai.extract([b"jpeg1", b"jpeg2"], "KEY")
        self.assertEqual(out, GOOD)
        url = post.call_args.args[0]
        self.assertTrue(url.endswith(ai.pick_models(LISTING)[0] + ":generateContent"), url)
        self.assertEqual(post.call_args.kwargs["headers"]["x-goog-api-key"], "KEY")
        parts = post.call_args.kwargs["json"]["contents"][0]["parts"]
        self.assertEqual(len(parts), 3)   # prompt + 2 images
        self.assertEqual(post.call_args.kwargs["json"]["generationConfig"]["temperature"], 0)

    def test_falls_back_to_next_model_on_429_and_404(self):
        seq = [Resp(429), Resp(404), Resp(200, reply(GOOD))]
        with mock.patch("ai.requests.get", return_value=Resp(200, LISTING)), \
             mock.patch("ai.requests.post", side_effect=seq) as post:
            self.assertEqual(ai.extract([b"x"], "KEY"), GOOD)
        self.assertEqual(post.call_count, 3)

    def test_all_models_fail(self):
        with mock.patch("ai.requests.get", return_value=Resp(200, LISTING)), \
             mock.patch("ai.requests.post", return_value=Resp(500)):
            with self.assertRaises(ai.AIUnavailable):
                ai.extract([b"x"], "KEY")

    def test_rejected_key_stops_immediately(self):
        with mock.patch("ai.requests.get", return_value=Resp(200, LISTING)), \
             mock.patch("ai.requests.post", return_value=Resp(403)) as post:
            with self.assertRaises(ai.AIUnavailable):
                ai.extract([b"x"], "BAD")
        self.assertEqual(post.call_count, 1)

    def test_model_listing_failure_is_unavailable_not_crash(self):
        import requests
        with mock.patch("ai.requests.get", side_effect=requests.ConnectionError("down")):
            with self.assertRaises(ai.AIUnavailable):
                ai.extract([b"x"], "KEY")

    def test_network_error_on_call_tries_next(self):
        import requests
        seq = [requests.Timeout("slow"), Resp(200, reply(GOOD))]
        with mock.patch("ai.requests.get", return_value=Resp(200, LISTING)), \
             mock.patch("ai.requests.post", side_effect=seq):
            self.assertEqual(ai.extract([b"x"], "KEY"), GOOD)

    def test_configured_models_skip_listing(self):
        with mock.patch("ai.requests.get") as get, mock.patch("ai.requests.post", return_value=Resp(200, reply(GOOD))) as post:
            ai.extract([b"x"], "KEY", ["my-model"])
        get.assert_not_called()
        self.assertTrue(post.call_args.args[0].endswith("models/my-model:generateContent"))

    def test_bad_reply_tries_next_then_gives_up(self):
        with mock.patch("ai.requests.get", return_value=Resp(200, LISTING)), \
             mock.patch("ai.requests.post", return_value=Resp(200, {"candidates": []})):
            with self.assertRaises(ai.AIUnavailable):
                ai.extract([b"x"], "KEY")


if __name__ == "__main__":
    unittest.main()


class ReadInGroups(unittest.TestCase):
    """A long file is read in small groups of pages and the answers are joined in page order."""

    def test_fifteen_pages_become_three_requests_with_real_page_numbers(self):
        seen = []

        def fake_run(parts, api_key, models, call_timeout, budget, max_tokens):
            labels = [p.get("text") for p in parts if str(p.get("text", "")).startswith("Page ")]
            seen.append(labels)
            return {"pages": [{"page": int(t.split()[1].rstrip(":")), "starts_paper": False} for t in labels]}

        with mock.patch.object(ai, "_run", side_effect=fake_run), mock.patch.object(ai, "_image_part", return_value={"inline_data": {}}):
            out = ai.extract_many([b"x"] * 15, "key", [])
        self.assertEqual(sorted(len(s) for s in seen), [5, 5, 5])
        self.assertEqual([e["page"] for e in out["pages"]], list(range(1, 16)))
        self.assertIn("Page 6:", [l for s in seen for l in s])

    def test_an_unusable_answer_for_any_group_means_the_reader_is_unavailable(self):
        with mock.patch.object(ai, "_run", return_value={"something": "else"}), \
                mock.patch.object(ai, "_image_part", return_value={"inline_data": {}}):
            with self.assertRaises(ai.AIUnavailable):
                ai.extract_many([b"x"] * 7, "key", [])


class HedgedRead(unittest.TestCase):
    def test_slow_first_model_does_not_hold_up_the_answer(self):
        import time as _t
        from unittest import mock

        class R:
            status_code = 200
            def __init__(self, text): self._t = text
            def json(self): return {"candidates": [{"content": {"parts": [{"text": self._t}]}}]}

        def fake_post(url, **kw):
            if "slow" in url:
                _t.sleep(3)
                return R('{"who": "slow"}')
            return R('{"who": "fast"}')

        with mock.patch.object(ai, "HEDGE_AFTER", 0.3), mock.patch.object(ai.requests, "post", fake_post):
            t = _t.time()
            out = ai._run([{"text": "x"}], "key", ["slow-model", "fast-model"], 10, 20, 100)
        self.assertEqual(out["who"], "fast")
        self.assertLess(_t.time() - t, 2)

    def test_failing_model_falls_through_to_the_next(self):
        from unittest import mock

        class R:
            def __init__(self, code, text="{}"): self.status_code, self._t = code, text
            def json(self): return {"candidates": [{"content": {"parts": [{"text": self._t}]}}]}

        def fake_post(url, **kw):
            return R(429) if "bad" in url else R(200, '{"ok": 1}')

        ai._COOL.clear()
        with mock.patch.object(ai.requests, "post", fake_post):
            self.assertEqual(ai._run([{"text": "x"}], "key", ["bad-model", "good-model"], 10, 20, 100)["ok"], 1)
            with mock.patch.object(ai.requests, "post", lambda *a, **k: R(500)):
                with self.assertRaises(ai.AIUnavailable):
                    ai._run([{"text": "x"}], "key", ["a-model", "b-model"], 10, 20, 100)
        ai._COOL.clear()


class ThinkingSetting(unittest.TestCase):
    def test_header_reading_turns_thinking_down_and_retries_when_a_model_rejects_it(self):
        from unittest import mock
        sent = []

        class R:
            def __init__(self, code, text='{"ok": 1}'): self.status_code, self._t = code, text
            def json(self): return {"candidates": [{"content": {"parts": [{"text": self._t}]}}]}

        def fake_post(url, json=None, **kw):
            cfg = json["generationConfig"]
            sent.append((url.split("/")[-1].split(":")[0], cfg.get("thinkingConfig")))
            if "thinkingConfig" in cfg and "gemini-3" in url:
                return R(400)               # pretend this model refuses the setting
            return R(200)

        ai._COOL.clear()
        with mock.patch.object(ai.requests, "post", fake_post):
            self.assertEqual(ai._run([{"text": "x"}], "k", ["gemini-2.5-flash"], 10, 20, 50)["ok"], 1)
            self.assertEqual(ai._run([{"text": "x"}], "k", ["gemini-3-flash"], 10, 20, 50)["ok"], 1)
        self.assertEqual(sent[0], ("gemini-2.5-flash", {"thinkingBudget": 0}))
        self.assertEqual(sent[1], ("gemini-3-flash", {"thinkingLevel": "minimal"}))
        self.assertEqual(sent[2], ("gemini-3-flash", None))          # the retry without the setting


class ReadAhead(unittest.TestCase):
    """A photo is read while the student fills in the form; the upload then uses that answer."""

    def setUp(self):
        ai.PAGE_CACHE.clear()
        self.good = {"page": 1, "starts_paper": True, "legible": True, "course_code": "BTITPC07IT3T"}

    def tearDown(self):
        ai.PAGE_CACHE.clear()

    def test_the_answer_read_ahead_is_used_and_no_second_request_is_made(self):
        calls = []

        def fake_run(parts, *a, **k):
            calls.append(1)
            return {"pages": [dict(self.good)]}

        with mock.patch.object(ai, "_run", side_effect=fake_run), mock.patch.object(ai, "_image_part", return_value={"inline_data": {}}):
            self.assertTrue(ai.prefetch_page(b"photo-1", "key"))
            self.assertFalse(ai.prefetch_page(b"photo-1", "key"))            # already being read
            out = ai.extract([b"photo-1"], "key")                              # waits for / reuses that answer
        self.assertEqual(len(calls), 1)
        self.assertEqual(out["course_code"], "BTITPC07IT3T")
        self.assertNotIn("starts_paper", out)

    def test_only_pages_not_read_ahead_are_sent_and_numbers_stay_right(self):
        sent = []

        def fake_run(parts, *a, **k):
            labels = [p["text"] for p in parts if str(p.get("text", "")).startswith("Page ")]
            sent.append(labels)
            return {"pages": [{"page": int(t.split()[1].rstrip(":")), "starts_paper": False} for t in labels]}

        with mock.patch.object(ai, "_run", side_effect=fake_run), mock.patch.object(ai, "_image_part", return_value={"inline_data": {}}):
            ai.prefetch_page(b"p2", "key")
            ai.cached_page(b"p2", 5)                                           # wait until page 2 is read ahead
            sent.clear()
            out = ai.extract_many([b"p1", b"p2", b"p3"], "key")
        self.assertEqual(sent, [["Page 1:", "Page 3:"]])                       # page 2 was not asked again
        self.assertEqual([e["page"] for e in out["pages"]], [1, 2, 3])

    def test_a_failed_read_ahead_is_forgotten_so_the_normal_read_can_try(self):
        with mock.patch.object(ai, "_run", side_effect=ai.AIUnavailable("down")), mock.patch.object(ai, "_image_part", return_value={}):
            ai.prefetch_page(b"bad", "key")
            self.assertIsNone(ai.cached_page(b"bad", 5))
        self.assertNotIn(ai._page_key(b"bad"), ai.PAGE_CACHE)

    def test_nothing_starts_without_a_key(self):
        self.assertFalse(ai.prefetch_page(b"x", ""))


class OverloadedModel(unittest.TestCase):
    def test_a_model_that_says_high_demand_is_skipped_for_a_while(self):
        ai._COOL.clear()
        calls = []

        def fake_post(url, **kw):
            calls.append(url)
            return Resp(503, {"error": {"message": "high demand"}}) if "busy-model" in url else Resp(200, reply(GOOD))

        with mock.patch("ai.requests.post", side_effect=fake_post):
            self.assertEqual(ai._run([{"text": "x"}], "k", ["busy-model", "ok-model"], 10, 20, 50), GOOD)
            calls.clear()
            self.assertEqual(ai._run([{"text": "x"}], "k", ["busy-model", "ok-model"], 10, 20, 50), GOOD)
        self.assertEqual(len(calls), 1)                       # the busy model was not asked again
        self.assertIn("ok-model", calls[0])
        ai._COOL.clear()
