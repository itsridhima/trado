"""The natural offline voice: finding the voice file, speed mapping, order, start signals, stopping, and the fallback."""

import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np

from trado.tts import TtsError, create_speaker
from trado.tts.piper_voice import PiperSpeaker, find_voice_file, length_scale_for


class FakeVoice:
    def __init__(self, seconds=0.05):
        self.seconds, self.texts = seconds, []

    def synthesize(self, text, config=None):
        self.texts.append(text)
        yield SimpleNamespace(audio_float_array=np.zeros(int(22050 * self.seconds), dtype=np.float32), sample_rate=22050)


def make_speaker(seconds=0.05):
    voice = FakeVoice(seconds)
    with mock.patch("piper.PiperVoice.load", return_value=voice), mock.patch("trado.tts.piper_voice.find_voice_file"):
        speaker = PiperSpeaker("anything")
    return speaker, voice


def wait_until(check, seconds=3.0):
    end = time.time() + seconds
    while time.time() < end:
        if check():
            return True
        time.sleep(0.01)
    return False


class VoiceFileTests(unittest.TestCase):
    def test_a_missing_voice_gives_a_clear_message(self):
        with self.assertRaises(TtsError) as caught:
            find_voice_file("no_such_voice_anywhere")
        self.assertIn("no_such_voice_anywhere.onnx", str(caught.exception))

    def test_a_voice_is_found_by_its_path(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "x.onnx"
            path.write_bytes(b"1")
            (Path(folder) / "x.onnx.json").write_text("{}")
            self.assertEqual(find_voice_file(str(path)), path)

    def test_the_voice_needs_both_its_files(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "x.onnx"
            path.write_bytes(b"1")
            with self.assertRaises(TtsError):
                find_voice_file(str(path))

    def test_speed_numbers_map_to_piper_lengths(self):
        self.assertEqual(length_scale_for(1), 1.0)
        self.assertLess(length_scale_for(5), 1.0)  # faster
        self.assertGreater(length_scale_for(-5), 1.0)  # slower
        self.assertEqual(length_scale_for(100), 0.6)  # never absurd


class SpeakerTests(unittest.TestCase):
    def setUp(self):
        self.play = mock.patch("sounddevice.play").start()
        self.halt = mock.patch("sounddevice.stop").start()
        self.addCleanup(mock.patch.stopall)

    def test_sentences_play_in_order_and_each_start_is_announced(self):
        speaker, voice = make_speaker()
        log = []
        speaker.say("First sentence here.", on_start=lambda: log.append("start 1"))
        speaker.say("Second sentence here.", on_start=lambda: log.append("start 2"))
        speaker.say("", on_start=lambda: log.append("done"))  # empty text: fires once everything before it has finished
        self.assertTrue(wait_until(lambda: log == ["start 1", "start 2", "done"]), log)
        self.assertEqual(voice.texts, ["First sentence here.", "Second sentence here."])
        self.assertEqual(self.play.call_count, 2)
        self.assertTrue(wait_until(lambda: not speaker.is_speaking()))

    def test_stop_forgets_what_is_waiting(self):
        speaker, _ = make_speaker(seconds=0.5)
        log = []
        speaker.say("Long sentence one.", on_start=lambda: log.append(1))
        speaker.say("Long sentence two.", on_start=lambda: log.append(2))
        self.assertTrue(wait_until(lambda: 1 in log))
        speaker.stop()
        time.sleep(0.8)
        self.assertEqual(log, [1])
        self.halt.assert_called()
        self.assertFalse(speaker.is_speaking())

    def test_a_voice_that_fails_on_one_sentence_does_not_crash_the_app(self):
        speaker, voice = make_speaker()
        voice.synthesize = mock.Mock(side_effect=RuntimeError("boom"))
        log = []
        speaker.say("This will fail to be made.", on_start=lambda: log.append("start"))
        self.assertTrue(wait_until(lambda: log == ["start"]))


class FallbackTests(unittest.TestCase):
    def test_a_missing_natural_voice_falls_back_to_the_windows_voice(self):
        settings = mock.Mock(tts_provider="piper", piper_voice="missing", tts_voice="", tts_rate=1)
        with mock.patch("trado.tts.piper_voice.PiperSpeaker", side_effect=TtsError("not there.")), \
                mock.patch("trado.tts.windows_sapi.WindowsSpeaker") as windows, mock.patch("builtins.print"):
            speaker = create_speaker(settings)
        windows.assert_called_once_with("", 1)
        self.assertIs(speaker, windows.return_value)


if __name__ == "__main__":
    unittest.main()
