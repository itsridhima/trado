"""Hear the free Piper neural voices in the voices folder, reading the same teaching sentence.

Run from the project folder:
    python -m tools.piper_samples            every voice in the voices folder, one after another
    python -m tools.piper_samples alba       only voices whose file name contains "alba"

Everything stays on your PC: nothing is sent anywhere and nothing is saved (the sound is played from memory).
"""

import io
import sys
import time
import wave
import winsound
from pathlib import Path

from piper import PiperVoice

VOICES = Path(__file__).resolve().parent.parent / "voices"
SAMPLE = (
    "Hi, I'm Trado. A candlestick shows four prices: where it opened, where it closed, "
    "and the highest and lowest points in between. This is for learning only, not financial advice."
)


def synthesize(voice: PiperVoice, text: str) -> bytes:
    """The spoken text as WAV bytes, in memory."""
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        voice.synthesize_wav(text, wav)
    return buffer.getvalue()


def main() -> int:
    wanted = sys.argv[1].lower() if len(sys.argv) > 1 else ""
    files = sorted(p for p in VOICES.glob("*.onnx") if wanted in p.name.lower())
    if not files:
        print(f"No voice files found in {VOICES}")
        return 1
    for path in files:
        print(f"\nVoice: {path.stem}")
        started = time.time()
        voice = PiperVoice.load(path)
        wav = synthesize(voice, SAMPLE)
        print(f"  (made in {time.time() - started:.1f} seconds)")
        winsound.PlaySound(wav, winsound.SND_MEMORY)  # plays to the end
    print("\nDone. Tell me which one you liked best.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
