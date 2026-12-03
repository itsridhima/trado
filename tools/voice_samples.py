"""Hear every voice Trado can use right now, reading the same teaching sentence.

Run from the project folder:
    python -m tools.voice_samples            each installed voice, at the normal speed and a little faster
    python -m tools.voice_samples --slow     also a little slower

Nothing is sent anywhere and nothing is saved; the voices are the ones already installed in Windows.
"""

import sys
import time

from trado.tts.windows_sapi import WindowsSpeaker, list_voices

SAMPLE = (
    "Hi, I'm Trado. A candlestick shows four prices: where it opened, where it closed, "
    "and the highest and lowest points in between. This is for learning only, not financial advice."
)


def main() -> int:
    voices = list_voices()
    if not voices:
        print("No voices found.")
        return 1
    rates = [0, 2] + ([-2] if "--slow" in sys.argv else [])
    for voice in voices:
        for rate in rates:
            print(f"\nVoice: {voice}   speed: {rate:+d}")
            speaker = WindowsSpeaker(voice, rate)
            speaker.say(SAMPLE)
            time.sleep(1.0)
            while speaker.is_speaking():
                time.sleep(0.2)
            speaker.stop()
    print("\nDone. To use one, tell me its name (and the speed number you liked).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
