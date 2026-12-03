"""Trado's engine: hold the hotkey, speak, release; Trado transcribes, looks at your screen and answers.

The engine does the work and announces what is happening through `emit(event)` (see trado/events.py). It never prints and
never opens a window, so the same engine can run behind the terminal (trado/main.py) or behind the app windows (later).

Everything that touches the outside world (speech-to-text, the AI, the microphone, the voice, the screenshot, the
sensitive-page check, the beep) is handed in, so tests can use fakes.
"""

import threading
from concurrent.futures import Future
from typing import Callable

from trado.audio import is_too_quiet
from trado.events import (AnswerEnd, Heard, Listening, Notice, Point, PointingDone, Recorded, Say, Sentence, Sorry, Thinking,
                          Transcribing)
from trado.llm import LlmError
from trado.memory import ConversationMemory, is_forget_request, is_non_answer
from trado.pointing import MARK, MAX_POINTS, PointTagFilter, moved_target, parse_point_tag, resolve_height_fix
from trado.privacy import redact_sensitive
from trado.screen import zoom_around
from trado.screen_need import needs_screenshot
from trado.stt import SttError
from trado.textsafe import sanitize_message, strip_control
from trado.tts.text import SentenceSplitter, clean_for_speech


REFINE_MAX_POINTS = 2  # close-up looks are done for the first this-many pointers of an answer
REFINE_WAIT_SECONDS = 12.0  # the longest the cursor waits for a close-up look before using the first guess


class Engine:
    def __init__(self, settings, emit: Callable, *, stt, llm, speaker, recorder, page_guard, capture, beep):
        self.settings = settings
        self._emit_raw = emit
        self.stt, self.llm, self.speaker, self.recorder = stt, llm, speaker, recorder
        self.page_guard, self.capture, self.beep = page_guard, capture, beep
        # Some AI models give an up-and-down pointer number that is too small by height/width. This was measured for the
        # default model with python -m tools.run_pointing_test, so the correction is applied only to models known to need it.
        self.height_fix = resolve_height_fix(settings.llm_model, settings.point_fix)
        self.memory = ConversationMemory(settings.memory_exchanges)  # recent questions and answers, text only, never saved

        # Each press of the hotkey starts a new "turn". Work belonging to an older turn
        # quietly stops itself, which is how pressing the key interrupts Trado.
        self._turn_lock = threading.Lock()
        self._turn = 0
        self._working = False  # True while an answer is being fetched or written
        self._interrupting = False  # True if the last key press interrupted Trado

    # ---------- announcing ----------

    def emit(self, event) -> None:
        """Send an event to the front end. A front end that fails must never stop Trado."""
        try:
            self._emit_raw(event)
        except Exception:
            pass

    def set_emit(self, emit: Callable) -> None:
        """Send events somewhere else from now on (the cursor front end uses this)."""
        self._emit_raw = emit

    def _is_current(self, turn: int) -> bool:
        return turn == self._turn

    # ---------- placing a pointer more exactly ----------

    def _start_refine(self, target, capture):
        """Start a close-up look at the spot the AI first pointed at. Returns a function that gives the more exact target
        (waiting a few seconds at most), or None when this isn't possible. Any problem means the first guess is used."""
        locate = getattr(self.llm, "locate", None)
        full = getattr(capture, "full", None)
        if not (self.settings.point_refine and locate and full is not None and target.label):
            return None
        geometry = capture.geometry
        cx, cy = target.x - geometry.left, target.y - geometry.top

        def look() -> object:
            zoom = zoom_around(full, cx, cy)
            found = locate(target.label, zoom.jpeg, zoom.size)
            if found is None:
                return target
            x, y = zoom.to_screen(*found)
            return moved_target(target, geometry, x, y)

        future: Future = Future()

        def work() -> None:
            try:
                future.set_result(look())
            except Exception as err:
                future.set_exception(err)

        threading.Thread(target=work, daemon=True).start()  # at most six of these per answer

        def result():
            try:
                return future.result(timeout=REFINE_WAIT_SECONDS)
            except Exception:
                return target

        return result

    # ---------- the hotkey ----------

    def on_press(self) -> None:
        with self._turn_lock:
            self._interrupting = self._working or self.speaker.is_speaking()
            self._working = False
            self._turn += 1  # cancels any answer still being written or spoken
        self.speaker.stop()
        try:
            if self.settings.beep:
                self.beep()
            self.recorder.start()
            self.emit(Listening())
        except Exception as err:
            self.emit(Notice(f"Could not open the microphone: {err}"))

    def on_release(self) -> None:
        wav = self.recorder.stop()
        if wav is None:
            self.emit(Notice("(Stopped.)" if self._interrupting else "(Too short, hold the key while you speak.)"))
            self._interrupting = False
            return
        self._interrupting = False
        with self._turn_lock:
            turn = self._turn
        info = (self.recorder.last_seconds, self.recorder.last_peak, self.recorder.volume_note())
        threading.Thread(target=self.handle_question, args=(wav, turn, *info), daemon=True).start()

    def stop(self) -> None:
        """Quit: stop any speech."""
        self.speaker.stop()

    # ---------- one question ----------

    def handle_question(self, wav: bytes, turn: int, seconds: float, peak: float, note: str) -> None:
        settings, emit = self.settings, self.emit
        self._working = True
        try:
            emit(Recorded(seconds, note))
            if is_too_quiet(peak):
                emit(Notice("(I barely heard anything, so I didn't send it. Speak closer to the mic or raise its volume.)"))
                return
            emit(Transcribing())
            try:
                question = self.stt.transcribe(wav)
            except SttError as err:
                if self._is_current(turn):
                    emit(Sorry(sanitize_message(str(err))))
                return
            if not self._is_current(turn):
                return
            if settings.debug:
                confidence = getattr(self.stt, "last_confidence", None)
                if confidence is not None:
                    emit(Notice(f"  [debug] speech confidence {confidence:.2f} (closer to 0 is better; below -1.0 is rejected)"))
            if not question:
                emit(Notice("(I didn't catch any words.)"))
                return
            question, hidden = redact_sensitive(strip_control(question))  # private-looking details never reach the AI
            if hidden:
                emit(Notice("(I hid what looked like private details in your words before asking the AI. Please don't say them aloud.)"))
            emit(Heard(question))

            if self.memory.max_exchanges and is_forget_request(question):
                self.memory.clear()
                reply = "Okay, I've forgotten our conversation."
                emit(Say(reply))
                self.speaker.say(reply)
                return

            image = None
            capture = None  # the screenshot plus where it came from, so a pointer position can become a real one
            if settings.send_screen:
                if settings.screen_mode == "auto" and not needs_screenshot(question, len(self.memory) > 0):
                    emit(Notice("(This isn't about your screen, so no screenshot was sent. Say \"look at my screen\" to include one.)"))
                else:
                    allowed, page_note = self.page_guard.check()  # may show a Yes/No box on login, KYC, bank or broker pages
                    if page_note:
                        emit(Notice(page_note))
                    if not self._is_current(turn):
                        return
                    if allowed:
                        try:
                            capture = self.capture(settings.screen_max_side)  # kept in memory only
                            image = capture.jpeg
                        except Exception as err:
                            emit(Notice(f"(Couldn't capture the screen: {type(err).__name__}. Answering without it.)"))

            emit(Thinking())
            started = False
            splitter = SentenceSplitter()
            shown_parts: list[str] = []  # exactly what you saw and heard, which is what gets remembered
            tag_filter = PointTagFilter()  # hides every [POINT:...] tag from the screen, the voice and the memory
            geometry = capture.geometry if capture else None
            marks_used = 0  # how many of the filter's tags have been handed out so far
            points_sent = 0

            def point_callback(tag: str | None):
                """Called by the voice at the moment the sentence after this tag starts being spoken."""
                nonlocal points_sent
                if settings.pointing == "off" or points_sent >= MAX_POINTS:
                    return None
                target = parse_point_tag(tag, geometry, correct_height=self.height_fix)
                if target is None:
                    return None
                points_sent += 1
                # A close-up look, running while the voice talks. Only for the first few things: each one costs about 2,000 of
                # Groq's free tokens and the free plan allows only about 7,000 a minute.
                refined = self._start_refine(target, capture) if points_sent <= REFINE_MAX_POINTS else None

                def fire() -> None:
                    if self._is_current(turn):
                        emit(Point(refined() if refined else target))

                return fire

            def say_with_points(spoken: str, callbacks: list) -> None:
                """Speak the text; the pointers for it fire (in order) when it starts."""
                if not callbacks:
                    if spoken:
                        self.speaker.say(spoken)
                    return

                def start_all() -> None:
                    for callback in callbacks:
                        callback()

                self.speaker.say(spoken, on_start=start_all)

            def emit_sentences(sentences: list[str]) -> None:
                """Show and speak finished sentences, after hiding anything that looks like private details."""
                nonlocal started, marks_used
                for sentence in sentences:
                    if not self._is_current(turn):
                        return
                    callbacks = []
                    for _ in range(sentence.count(MARK)):  # tags that stood in this sentence, in order
                        if marks_used < len(tag_filter.tags):
                            callback = point_callback(tag_filter.tags[marks_used])
                            marks_used += 1
                            if callback:
                                callbacks.append(callback)
                    text = sentence.replace(MARK, "").strip()
                    spoken = ""
                    if text:
                        shown, _ = redact_sensitive(strip_control(text))
                        emit(Sentence(shown, first=not started))
                        started = True
                        shown_parts.append(shown)
                        spoken = clean_for_speech(shown)
                    say_with_points(spoken, callbacks)

            try:
                for piece in self.llm.stream_answer(
                    question, image, self.memory.messages(),
                    cancelled=lambda: not self._is_current(turn),
                    image_size=capture.image_size if capture else None,
                ):
                    if not self._is_current(turn):
                        return  # you pressed the key again: stop quietly
                    emit_sentences(splitter.feed(tag_filter.feed(piece)))
                emit_sentences(splitter.feed(tag_filter.flush()))
                emit_sentences(splitter.flush())
                emit(AnswerEnd())
                if points_sent and self._is_current(turn):
                    # Runs once everything queued before it has been spoken: the cursor may go back now.
                    self.speaker.say("", on_start=lambda: self._is_current(turn) and emit(PointingDone()))
            except LlmError as err:
                if self._is_current(turn):
                    emit(Sorry(sanitize_message(str(err)), mid_answer=started))
            finally:
                spoken_answer = " ".join(shown_parts)
                # An interrupted answer is remembered (you heard that part), but "I didn't catch that" is not.
                if shown_parts and not is_non_answer(spoken_answer):
                    self.memory.add(question, spoken_answer)
        except Exception as err:  # never let one bad request kill the app
            if self._is_current(turn):
                emit(Notice(f"Unexpected error ({type(err).__name__}). Please try again.", leading_newline=True))
        finally:
            if self._is_current(turn):
                self._working = False
