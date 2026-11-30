"""The messages Trado's engine sends out while it works.

The engine never prints and never opens a window. It just announces what is happening, and a "front end" decides
what to do with each message: the terminal front end (trado/main.py) prints them, and the app front end (later) will
move the cursor, open windows and so on. Messages are small, plain, read-only records.
"""

from dataclasses import dataclass

from trado.pointing import Target


@dataclass(frozen=True)
class Listening:
    """The microphone is open: you can talk."""


@dataclass(frozen=True)
class Recorded:
    """Your question was recorded (how long, and a plain note about the volume)."""

    seconds: float
    note: str


@dataclass(frozen=True)
class Transcribing:
    """Your speech is being turned into words."""


@dataclass(frozen=True)
class Heard:
    """What Trado understood you said (private-looking details already hidden)."""

    text: str


@dataclass(frozen=True)
class Thinking:
    """The question has been sent and the answer is being written."""


@dataclass(frozen=True)
class Say:
    """A short reply from Trado itself (not from the AI), for example after 'forget that'."""

    text: str


@dataclass(frozen=True)
class Sentence:
    """One finished sentence of the answer, already cleaned. `first` is True for the first sentence of an answer."""

    text: str
    first: bool


@dataclass(frozen=True)
class AnswerEnd:
    """The answer finished normally."""


@dataclass(frozen=True)
class Point:
    """Where on the real screen the answer is about (already validated and corrected)."""

    target: Target


@dataclass(frozen=True)
class PointingDone:
    """Everything Trado has said (and pointed at) for this answer has been spoken: the cursor can go back now."""


@dataclass(frozen=True)
class Notice:
    """A plain message for the user (a hint, a skipped step, a wait). `leading_newline` starts it on a fresh line."""

    text: str
    leading_newline: bool = False


@dataclass(frozen=True)
class Sorry:
    """Something went wrong in a way the user should hear about. `mid_answer` is True if part of the answer was already shown."""

    message: str
    mid_answer: bool = False
