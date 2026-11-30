"""The engine announces what it does through events (it never prints). These tests run it with fakes and watch the events."""

import os
import threading
import time
import unittest
from unittest import mock

from trado import config
from trado.engine import Engine
from trado.events import (AnswerEnd, Heard, Listening, Notice, Point, PointingDone, Recorded, Say, Sentence, Sorry, Thinking,
                          Transcribing)
from trado.llm.base import LlmError
from trado.screen import Capture

from tests.test_pipeline import FAKE_KEY, FakeLlm, FakeRecorder, FakeSpeaker, FakeStt, says


def make_settings(**env):
    base = {"GROQ_API_KEY": FAKE_KEY, "TRADO_MEMORY": "5", "TRADO_TTS": "off", "TRADO_SEND_SCREEN": "false",
            "TRADO_POINT_FIX": "none"}
    base.update(env)
    with mock.patch.dict(os.environ, base, clear=True), mock.patch("trado.config.find_env_file", return_value=None):
        return config.load_settings()


class QueuedSpeaker:
    """A voice that only 'speaks' when the test says so, one item at a time, like the real one."""

    def __init__(self):
        self.items, self.said = [], []

    def say(self, text, on_start=None):
        self.items.append((text, on_start))

    def stop(self):
        self.items.clear()

    def is_speaking(self):
        return bool(self.items)

    def play_all(self, log):
        while self.items:
            text, on_start = self.items.pop(0)
            if text:
                log.append(("says", text))
                self.said.append(text)
            if on_start:
                on_start()


class Run:
    """One engine with fakes and a list that collects every event."""

    def __init__(self, questions, script, emit=None, speaker=None, **env):
        self.events = []
        self.speaker = speaker or FakeSpeaker()
        self.llm = FakeLlm(script)
        self.recorder = FakeRecorder()
        guard = mock.Mock(check=mock.Mock(return_value=(True, "")))
        capture = mock.Mock(return_value=Capture(b"shot", (1568, 980), (0, 0, 1920, 1200)))
        self.engine = Engine(
            make_settings(**env), emit or self.events.append, stt=FakeStt(questions), llm=self.llm, speaker=self.speaker,
            recorder=self.recorder, page_guard=guard, capture=capture, beep=mock.Mock(),
        )

    def ask(self):
        self.engine.on_press()
        before = threading.active_count()
        self.engine.on_release()
        deadline = time.time() + 5
        while threading.active_count() > before and time.time() < deadline:
            time.sleep(0.01)
        time.sleep(0.02)

    def kinds(self):
        return [type(e) for e in self.events]


class EventOrderTests(unittest.TestCase):
    def test_a_normal_answer_announces_each_step_in_order(self):
        r = Run(["What is a SIP?"], [says("A SIP invests a fixed amount regularly. ", "It is popular in India.")])
        r.ask()
        self.assertEqual(r.kinds()[:4], [Listening, Recorded, Transcribing, Heard])
        self.assertIn(Thinking, r.kinds())
        sentences = [e for e in r.events if isinstance(e, Sentence)]
        self.assertEqual([s.first for s in sentences], [True, False])
        self.assertEqual(r.kinds()[-1], AnswerEnd)
        self.assertEqual(r.speaker.said[0], "A SIP invests a fixed amount regularly.")

    def test_what_you_said_is_announced_without_private_details(self):
        r = Run(["my PAN is ABCDE1234F what is a SIP"], [says("A SIP invests regularly.")])
        r.ask()
        heard = [e for e in r.events if isinstance(e, Heard)][0]
        self.assertNotIn("ABCDE1234F", heard.text)
        self.assertTrue(any(isinstance(e, Notice) and "hid" in e.text for e in r.events))

    def test_a_screen_answer_announces_a_real_screen_position(self):
        r = Run(["what is this button on my screen"], [says("That is the quantity box. [POINT:784,490:Quantity box]")],
                TRADO_SEND_SCREEN="true", TRADO_SCREEN_MODE="always")
        r.ask()
        points = [e for e in r.events if isinstance(e, Point)]
        self.assertEqual(len(points), 1)
        self.assertEqual(points[0].target.label, "Quantity box")
        self.assertTrue(all("[POINT" not in e.text for e in r.events if isinstance(e, Sentence)))  # the tag is never shown

    def test_no_point_event_when_pointing_is_off(self):
        r = Run(["what is this on my screen"], [says("That is a box. [POINT:10,10:Box]")],
                TRADO_SEND_SCREEN="true", TRADO_SCREEN_MODE="always", TRADO_POINTING="off")
        r.ask()
        self.assertFalse(any(isinstance(e, Point) for e in r.events))

    def test_forget_that_announces_a_short_reply_from_trado(self):
        r = Run(["What is a SIP?", "forget that"], [says("A SIP invests regularly.")])
        r.ask()
        r.ask()
        says_ = [e for e in r.events if isinstance(e, Say)]
        self.assertEqual(len(says_), 1)
        self.assertIn("forgotten", says_[0].text)

    def test_an_error_before_any_words_and_one_in_the_middle_are_told_apart(self):
        r = Run(["q1"], [LlmError("The AI is busy.")])
        r.ask()
        sorry = [e for e in r.events if isinstance(e, Sorry)][0]
        self.assertFalse(sorry.mid_answer)

        def breaks_midway():
            yield "This first sentence is long enough to count. Another sentence follows it. "  # needs 25+ characters to be released
            raise LlmError("Connection dropped.")

        r2 = Run(["q2"], [breaks_midway])
        r2.ask()
        sorry2 = [e for e in r2.events if isinstance(e, Sorry)][0]
        self.assertTrue(sorry2.mid_answer)


SCREEN = dict(TRADO_SEND_SCREEN="true", TRADO_SCREEN_MODE="always")
THREE = ("[POINT:200,100:Head and shoulders]Head and shoulders is a reversal pattern with three peaks. "
         "[POINT:600,300:Bearish flag]A bearish flag is a short pause during a fall. "
         "[POINT:900,500:Descending triangle]A descending triangle has a flat floor and falling highs.")


class SeveralPointersEngineTests(unittest.TestCase):
    def play(self, r):
        log = []
        r.events.clear()
        r.speaker.play_all(log)
        return log

    def test_each_thing_is_pointed_at_when_its_sentence_starts_and_then_the_cursor_is_released(self):
        speaker = QueuedSpeaker()
        r = Run(["explain these on my screen"], [says(THREE)], speaker=speaker, **SCREEN)
        r.ask()
        order = []
        r.events.clear()
        # play the queued speech, noting spoken text and pointer events in the order they happen
        original = r.engine.emit
        r.engine.set_emit(lambda e: (order.append(("point", e.target.label)) if isinstance(e, Point)
                                    else order.append(("done",)) if isinstance(e, PointingDone) else None))
        while speaker.items:
            text, on_start = speaker.items.pop(0)
            if text:
                order.append(("says", text[:20]))
            if on_start:
                on_start()
        self.assertEqual([o[0] for o in order], ["says", "point", "says", "point", "says", "point", "done"])  # each sentence starts, then its pointer fires, together
        self.assertEqual([o[1] for o in order if o[0] == "point"],
                         ["Head and shoulders", "Bearish flag", "Descending triangle"])

    def test_the_tags_are_never_shown_spoken_or_remembered(self):
        speaker = QueuedSpeaker()
        r = Run(["explain these on my screen", "and again"], [says(THREE), says("Sure thing. ")], speaker=speaker, **SCREEN)
        r.ask()
        for e in r.events:
            if isinstance(e, Sentence):
                self.assertNotIn("POINT", e.text)
                self.assertNotIn("", e.text)
        spoken = " ".join(t for t, _ in speaker.items)
        self.assertNotIn("POINT", spoken)
        r.ask()
        remembered = " ".join(m["content"] for m in r.llm.calls[1]["history"])
        self.assertNotIn("POINT", remembered)
        self.assertNotIn("", remembered)

    def test_no_more_than_six_things_are_pointed_at(self):
        text = "".join(f"[POINT:{100 + i},{100 + i}:Item {i}]Item number {i} is explained in this sentence. " for i in range(9))
        r = Run(["explain these on my screen"], [says(text)], **SCREEN)
        r.ask()
        self.assertEqual(len([e for e in r.events if isinstance(e, Point)]), 6)

    def test_an_old_style_single_tag_at_the_end_still_points_once(self):
        r = Run(["what is this on my screen"], [says("That is the quantity box. [POINT:784,490:Quantity box]")], **SCREEN)
        r.ask()
        self.assertEqual(len([e for e in r.events if isinstance(e, Point)]), 1)
        self.assertEqual(len([e for e in r.events if isinstance(e, PointingDone)]), 1)

    def test_a_tag_that_is_none_or_broken_points_nowhere_and_the_cursor_is_not_held(self):
        for tag in ("[POINT:none]", "[POINT:x,y:bad]"):
            r = Run(["q"], [says("Nothing to point at here. " + tag)], **SCREEN)
            r.ask()
            self.assertFalse(any(isinstance(e, (Point, PointingDone)) for e in r.events), tag)

    def test_an_item_that_is_not_there_is_simply_not_pointed_at(self):
        r = Run(["where is the descending flag on my screen"],
                [says("I can't see a descending flag here. The closest is a descending triangle. [POINT:none]")], **SCREEN)
        r.ask()
        self.assertFalse(any(isinstance(e, Point) for e in r.events))

    def test_pressing_the_key_again_stops_the_pointers(self):
        speaker = QueuedSpeaker()
        r = Run(["explain these on my screen"], [says(THREE)], speaker=speaker, **SCREEN)
        r.ask()
        queued = list(speaker.items)
        r.engine.on_press()  # a new turn begins: anything still waiting is out of date
        r.events.clear()
        for _, on_start in queued:
            if on_start:
                on_start()
        self.assertFalse(any(isinstance(e, (Point, PointingDone)) for e in r.events))


class SafetyTests(unittest.TestCase):
    def test_a_front_end_that_crashes_does_not_stop_trado(self):
        def broken(_event):
            raise RuntimeError("window closed")

        r = Run(["What is a SIP?"], [says("A SIP invests regularly.")], emit=broken)
        r.ask()
        self.assertEqual(r.speaker.said, ["A SIP invests regularly."])  # it still answered out loud

    def test_the_engine_itself_never_prints(self):
        import contextlib
        import io

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            r = Run(["What is a SIP?"], [says("A SIP invests regularly.")])
            r.ask()
        self.assertEqual(out.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
