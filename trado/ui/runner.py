"""Runs Trado with the glowing cursor.

The Qt event loop must own the main thread, while the hotkey and the engine work on their own threads. Events from the
engine are handed to the main thread through a Qt signal (safe between threads), where they are printed as usual and,
for a pointing event, the glowing cursor flies to the spot. Pressing the hotkey again makes the cursor come back.
"""

import signal
from typing import Callable

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import QApplication

from trado.events import Point, PointingDone, Thinking
from trado.ui.overlay import CursorCompanion


class _Bridge(QObject):
    event = Signal(object)  # emitted from any thread; delivered on the main thread
    cancel = Signal()


def make_app() -> QApplication:
    """Create the Qt application. Do this BEFORE asking Windows for per-monitor scaling: Qt sets that up itself."""
    app = QApplication.instance() or QApplication([])
    app.setQuitOnLastWindowClosed(False)
    return app


class CursorFront:
    """The cursor front end: prints the engine's events and flies the glowing cursor to pointing targets."""

    def __init__(self, app: QApplication, engine, print_event: Callable):
        self.app = app
        self.engine = engine
        self.companion = CursorCompanion()
        self.bridge = _Bridge()
        self._print_event = print_event
        self.bridge.event.connect(self._on_event)
        self.bridge.cancel.connect(self.companion.cancel)
        engine.set_emit(self.bridge.event.emit)  # the engine thread -> the main thread

    def _on_event(self, event) -> None:
        try:
            self._print_event(event)
        except Exception:
            pass
        if isinstance(event, Thinking):
            self.companion.begin_answer()  # a new answer: forget anything left over
        elif isinstance(event, Point):
            self.companion.point_physical(event.target.x, event.target.y, event.target.label)  # visit it, in order
        elif isinstance(event, PointingDone):
            self.companion.finish()  # everything has been said: go back after the last one

    def wrap_press(self, press: Callable) -> Callable:
        """Pressing the hotkey again brings the cursor back, then does what it always did."""

        def on_press() -> None:
            self.bridge.cancel.emit()
            press()

        return on_press

    def run(self, hotkey) -> None:
        """Show the cursor, start the hotkey, and keep going until Ctrl+C."""
        self.companion.start()
        hotkey.start()
        signal.signal(signal.SIGINT, lambda *_: self.app.quit())
        keepalive = QTimer()  # lets Python notice Ctrl+C while Qt is running
        keepalive.timeout.connect(lambda: None)
        keepalive.start(100)
        self._keepalive = keepalive
        self.app.exec()
