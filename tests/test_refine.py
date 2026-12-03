"""The close-up second look that places each pointer more exactly (zoom, mapping back, fallbacks)."""

import unittest
from unittest import mock

from PIL import Image

from trado.events import Point
from trado.llm.groq_vision import parse_location
from trado.pointing import Geometry, Target, moved_target
from trado.screen import Capture, Zoom, zoom_around

from tests.test_engine_events import Run
from tests.test_pipeline import FakeLlm, says


class ZoomTests(unittest.TestCase):
    def setUp(self):
        self.screen = Image.new("RGB", (1920, 1200), (200, 200, 200))

    def test_the_piece_is_centred_on_the_point_and_enlarged(self):
        zoom = zoom_around(self.screen, 960, 600)
        self.assertEqual((zoom.left, zoom.top, zoom.width, zoom.height), (708, 442, 504, 315))
        self.assertEqual(zoom.size, (1008, 630))

    def test_the_piece_stays_inside_the_screen(self):
        corner = zoom_around(self.screen, 5, 5)
        self.assertEqual((corner.left, corner.top), (0, 0))
        far = zoom_around(self.screen, 1915, 1195)
        self.assertEqual((far.left + far.width, far.top + far.height), (1920, 1200))

    def test_a_tiny_screen_is_used_whole(self):
        zoom = zoom_around(Image.new("RGB", (300, 200)), 150, 100)
        self.assertEqual((zoom.left, zoom.top, zoom.width, zoom.height), (0, 0, 300, 200))

    def test_a_position_in_the_enlarged_picture_maps_back_to_the_screen(self):
        zoom = Zoom(b"", (1008, 630), 708, 442, 504, 315)
        self.assertEqual(zoom.to_screen(0, 0), (708, 442))
        self.assertEqual(zoom.to_screen(504, 315), (960, 599.5))
        self.assertEqual(zoom.to_screen(1008, 630), (1212, 757))


class MovedTargetTests(unittest.TestCase):
    def test_the_target_moves_to_the_new_screen_spot(self):
        geometry = Geometry(1008, 630, 1920, 0, 1920, 1200)  # a second monitor to the right
        old = Target(x=2500, y=500, label="Box", across=0.5, down=0.5, image_x=300, image_y=263)
        new = moved_target(old, geometry, 600, 300)
        self.assertEqual((new.x, new.y, new.label), (2520, 300, "Box"))
        self.assertEqual((new.image_x, new.image_y), (315, 158))

    def test_it_is_clamped_to_the_monitor(self):
        geometry = Geometry(1008, 630, 0, 0, 1920, 1200)
        new = moved_target(Target(1, 1, "B", 0, 0, 0, 0), geometry, 99999, -5)
        self.assertEqual((new.x, new.y), (1919, 0))


class ParseLocationTests(unittest.TestCase):
    def test_a_plain_answer_is_read(self):
        self.assertEqual(parse_location("523,110", (1008, 630)), (523, 110))
        self.assertEqual(parse_location(" (523, 110) ", (1008, 630)), (523, 110))
        self.assertEqual(parse_location("<think>hmm</think>40,50", (1008, 630)), (40, 50))

    def test_anything_else_is_ignored(self):
        for text in ("none", "", "It is at about 5 and 6 pixels", "5,6,7 and more words here", "2000,10", "10,900"):
            self.assertIsNone(parse_location(text, (1008, 630)), text)


class RefiningLlm(FakeLlm):
    def __init__(self, script, answer):
        super().__init__(script)
        self.asked = []
        self._answer = answer

    def locate(self, label, image_jpeg, image_size):
        self.asked.append((label, image_size))
        if isinstance(self._answer, Exception):
            raise self._answer
        return self._answer


def run_screen_question(answer, **env):
    """Ask one screen question; the AI's first guess is the middle of the screen. Returns (events, the llm)."""
    env = {"TRADO_SEND_SCREEN": "true", "TRADO_SCREEN_MODE": "always", **env}
    llm = RefiningLlm([says("That is the box. [POINT:504,315:Box]")], answer)
    run = Run(["what is this on my screen"], [], **env)
    run.engine.llm = llm
    full = Image.new("RGB", (1920, 1200))
    run.engine.capture = mock.Mock(return_value=Capture(b"shot", (1008, 630), (0, 0, 1920, 1200), full))
    run.ask()
    return [e for e in run.events if isinstance(e, Point)], llm


class EngineRefineTests(unittest.TestCase):
    def test_the_close_up_answer_moves_the_pointer(self):
        points, llm = run_screen_question((504, 315))  # the middle of the enlarged piece
        self.assertEqual(len(points), 1)
        self.assertEqual(llm.asked, [("Box", (1008, 630))])
        self.assertEqual((points[0].target.x, points[0].target.y), (960, 599))  # the piece is centred on the first guess

    def test_a_close_up_that_finds_it_elsewhere_in_the_piece_moves_the_pointer_there(self):
        points, _ = run_screen_question((0, 0))  # the top-left corner of the enlarged piece
        self.assertEqual((points[0].target.x, points[0].target.y), (708, 442))

    def test_no_answer_keeps_the_first_guess(self):
        points, llm = run_screen_question(None)
        self.assertEqual(len(llm.asked), 1)
        self.assertEqual((points[0].target.x, points[0].target.y), (960, 600))  # 504/1008 and 315/630 of the screen

    def test_a_failed_close_up_keeps_the_first_guess(self):
        points, _ = run_screen_question(RuntimeError("boom"))
        self.assertEqual(len(points), 1)
        self.assertEqual((points[0].target.x, points[0].target.y), (960, 600))

    def test_only_the_first_two_pointers_get_a_close_up(self):
        llm = RefiningLlm([says("One. [POINT:100,100:A]First thing here. [POINT:200,200:B]Second thing here. "
                                "[POINT:300,300:C]Third thing here.")], (504, 315))
        run = Run(["what is this on my screen"], [], TRADO_SEND_SCREEN="true", TRADO_SCREEN_MODE="always")
        run.engine.llm = llm
        full = Image.new("RGB", (1920, 1200))
        run.engine.capture = mock.Mock(return_value=Capture(b"shot", (1008, 630), (0, 0, 1920, 1200), full))
        run.ask()
        self.assertEqual(sorted(label for label, _ in llm.asked), ["A", "B"])  # they run side by side
        self.assertEqual(len([e for e in run.events if isinstance(e, Point)]), 3)

    def test_it_can_be_switched_off(self):
        points, llm = run_screen_question((0, 0), TRADO_POINT_REFINE="false")
        self.assertEqual(llm.asked, [])
        self.assertEqual((points[0].target.x, points[0].target.y), (960, 600))


if __name__ == "__main__":
    unittest.main()
