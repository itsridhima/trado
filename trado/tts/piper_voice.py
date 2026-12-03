"""A natural-sounding offline voice (Piper). Free, runs on your PC, nothing is sent anywhere or saved.

Two background threads: one turns each sentence into sound (a fraction of a second per sentence), the other plays the
sounds one after another and says exactly when each begins, so the glowing cursor can move in time with the words.
"""

import queue
import threading
import time
from pathlib import Path
from typing import Callable

import numpy as np

from trado.tts.base import Speaker, TtsError

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_VOICE = "en_GB-jenny_dioco-medium"


def find_voice_file(name: str) -> Path:
    """The .onnx file for a voice. `name` can be a voice name ("en_GB-jenny_dioco-medium") or a path to a .onnx file."""
    name = (name or DEFAULT_VOICE).strip()
    candidate = Path(name)
    options = [candidate] if candidate.suffix == ".onnx" else [PROJECT_ROOT / "voices" / f"{name}.onnx"]
    if candidate.suffix == ".onnx" and not candidate.is_absolute():
        options.append(PROJECT_ROOT / candidate)
    for path in options:
        if path.is_file() and path.with_name(path.name + ".json").is_file():
            return path
    raise TtsError(
        f"The Piper voice '{name}' was not found. Put its two files ({name}.onnx and {name}.onnx.json) in the "
        f"'voices' folder of the Trado project."
    )


def length_scale_for(rate: int) -> float:
    """Trado's speed number (-10 slow to 10 fast, 1 = normal) as Piper's phoneme length (smaller = faster)."""
    return min(1.6, max(0.6, 1.0 - 0.05 * (rate - 1)))


class PiperSpeaker(Speaker):
    def __init__(self, voice: str = "", rate: int = 1):
        try:
            from piper import PiperVoice, SynthesisConfig  # noqa: F401  (checked here so a missing install is a clear message)
            import sounddevice  # noqa: F401
        except Exception as err:
            raise TtsError(f"The Piper voice needs its package installed ({type(err).__name__}). Run: pip install piper-tts")
        path = find_voice_file(voice)
        try:
            self._voice = PiperVoice.load(path)
        except Exception as err:
            raise TtsError(f"Couldn't load the Piper voice file ({type(err).__name__}).")
        self._config = SynthesisConfig(length_scale=length_scale_for(rate))
        self._generation = 0  # bumped by stop(): work from an older generation is thrown away
        self._lock = threading.Lock()
        self._to_make: queue.Queue = queue.Queue()
        self._to_play: queue.Queue = queue.Queue()
        self._waiting = 0  # sentences handed in and not finished yet
        self._playing = False
        threading.Thread(target=self._make_loop, daemon=True).start()
        threading.Thread(target=self._play_loop, daemon=True).start()

    # ---------- the Speaker interface ----------

    def say(self, text: str, on_start: Callable[[], None] | None = None) -> None:
        if not (text.strip() or on_start):
            return
        with self._lock:
            self._waiting += 1
            generation = self._generation
        self._to_make.put((generation, text, on_start))

    def stop(self) -> None:
        with self._lock:
            self._generation += 1
            self._waiting = 0
        for box in (self._to_make, self._to_play):
            try:
                while True:
                    box.get_nowait()
            except queue.Empty:
                pass
        try:
            import sounddevice

            sounddevice.stop()
        except Exception:
            pass

    def is_speaking(self) -> bool:
        return self._waiting > 0 or self._playing

    # ---------- the two threads ----------

    def _current(self, generation: int) -> bool:
        return generation == self._generation

    def _make_loop(self) -> None:
        while True:
            generation, text, on_start = self._to_make.get()
            samples, rate = None, 22050
            if text.strip():
                try:
                    chunks = list(self._voice.synthesize(text, self._config))
                    if chunks:
                        samples = np.concatenate([chunk.audio_float_array for chunk in chunks])
                        rate = chunks[0].sample_rate
                except Exception:
                    samples = None  # a sentence that can't be made is skipped; it never crashes the app
            if self._current(generation):
                self._to_play.put((generation, samples, rate, on_start))

    def _play_loop(self) -> None:
        import sounddevice

        while True:
            generation, samples, rate, on_start = self._to_play.get()
            if not self._current(generation):
                continue
            self._playing = True
            try:
                if samples is not None and len(samples):
                    padded = np.concatenate([samples, np.zeros(int(rate * 0.12), dtype=samples.dtype)])  # a short pause
                    sounddevice.play(padded, rate)
                if on_start:
                    try:
                        on_start()
                    except Exception:
                        pass
                if samples is not None and len(samples):
                    end = time.monotonic() + len(padded) / rate
                    while time.monotonic() < end and self._current(generation):
                        time.sleep(0.02)
            except Exception:
                pass  # a failed sentence should never crash the app
            finally:
                self._playing = False
                with self._lock:
                    if self._current(generation) and self._waiting > 0:
                        self._waiting -= 1
