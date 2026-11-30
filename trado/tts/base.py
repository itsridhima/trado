"""The voice-out interface. Any provider (Windows voice, an offline neural voice, ...) implements this."""

from abc import ABC, abstractmethod
from typing import Callable


class TtsError(Exception):
    """Voice setup or playback failed. The message is safe and friendly to show the user."""


class Speaker(ABC):
    @abstractmethod
    def say(self, text: str, on_start: Callable[[], None] | None = None) -> None:
        """Queue text to be spoken. Returns immediately; sentences play in the order queued.

        `on_start` is called (on the voice's own thread) at the moment this text begins to be spoken, which is how the
        glowing cursor moves in time with the words. Empty text is allowed: it speaks nothing, and `on_start` is called
        once everything queued before it has finished."""

    @abstractmethod
    def stop(self) -> None:
        """Stop talking right now and forget anything still queued."""

    def is_speaking(self) -> bool:
        """True while a voice is talking or has sentences waiting."""
        return False


class NullSpeaker(Speaker):
    """Used when voice is turned off (TRADO_TTS=off): everything stays text only."""

    def say(self, text: str, on_start: Callable[[], None] | None = None) -> None:
        if on_start:
            try:
                on_start()  # there is no voice to wait for
            except Exception:
                pass

    def stop(self) -> None:
        pass
