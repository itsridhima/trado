"""Offline tests for the cursor's position maths (no window is shown)."""

import unittest

from PySide6.QtCore import QPointF

from trado.ui.overlay import bend_point, bezier, clean_label, ease, logical_to_physical, physical_to_logical


class PositionTests(unittest.TestCase):
    def test_a_100_percent_screen_changes_nothing(self):
        self.assertEqual(physical_to_logical(500, 300, 0, 0, 1.0), (500, 300))

    def test_a_150_percent_screen_scales_down_from_the_screen_corner(self):
        x, y = physical_to_logical(1500, 900, 0, 0, 1.5)
        self.assertEqual((round(x), round(y)), (1000, 600))

    def test_the_second_screen_keeps_its_own_corner(self):
        # a screen whose top-left is at (1920, 0): its corner must stay where it is, only distances shrink
        x, y = physical_to_logical(1920 + 300, 150, 1920, 0, 1.5)
        self.assertEqual((round(x), round(y)), (1920 + 200, 100))
        self.assertEqual(physical_to_logical(1920, 0, 1920, 0, 1.5), (1920, 0))

    def test_going_there_and_back_gives_the_same_pixel(self):
        for dpr in (1.0, 1.25, 1.5, 2.0):
            lx, ly = physical_to_logical(1234, 567, 0, 0, dpr)
            px, py = logical_to_physical(lx, ly, 0, 0, dpr)
            self.assertAlmostEqual(px, 1234)
            self.assertAlmostEqual(py, 567)


class FlightTests(unittest.TestCase):
    def test_the_flight_starts_and_ends_exactly_on_the_points(self):
        a, b = QPointF(100, 100), QPointF(800, 500)
        bend = bend_point(a, b)
        start, end = bezier(a, bend, b, 0.0), bezier(a, bend, b, 1.0)
        self.assertEqual((start.x(), start.y()), (100, 100))
        self.assertEqual((end.x(), end.y()), (800, 500))

    def test_the_flight_arcs_away_from_the_straight_line(self):
        a, b = QPointF(0, 0), QPointF(1000, 0)
        mid = bezier(a, bend_point(a, b), b, 0.5)
        self.assertGreater(abs(mid.y()), 10)

    def test_easing_runs_from_zero_to_one(self):
        self.assertEqual(ease(0.0), 0.0)
        self.assertEqual(ease(1.0), 1.0)
        self.assertLess(ease(0.25), 0.25)  # slow start

    def test_a_label_is_short_and_one_line(self):
        self.assertEqual(clean_label("Buy\n  button"), "Buy button")
        self.assertLessEqual(len(clean_label("x" * 100)), 28)



class ScreenPickerTests(unittest.TestCase):
    def test_a_125_percent_screen_is_picked_by_its_real_size(self):
        from trado.ui.overlay import screen_index_for_physical

        screens = [(0, 0, 1536, 960, 1.25)]  # looks 1536 wide to Qt, really 1920 wide
        self.assertEqual(screen_index_for_physical(screens, 1900, 1190), 0)

    def test_the_right_hand_screen_is_found(self):
        from trado.ui.overlay import screen_index_for_physical

        screens = [(0, 0, 1536, 960, 1.25), (1920, 0, 1920, 1080, 1.0)]
        self.assertEqual(screen_index_for_physical(screens, 2500, 500), 1)
        self.assertEqual(screen_index_for_physical(screens, 500, 500), 0)

    def test_a_point_off_every_screen_falls_back_to_the_first(self):
        from trado.ui.overlay import screen_index_for_physical

        self.assertEqual(screen_index_for_physical([(0, 0, 1000, 800, 1.0)], 5000, 5000), 0)

    def test_the_target_lands_in_the_right_place_on_a_125_percent_screen(self):
        # the real pixel (960, 600) on a 1920x1200 screen shown at 125% is the middle of Qt's 1536x960 screen
        x, y = physical_to_logical(960, 600, 0, 0, 1.25)
        self.assertEqual((round(x), round(y)), (768, 480))


class PointPlanTests(unittest.TestCase):
    def plan(self):
        from trado.ui.overlay import PointPlan

        return PointPlan()

    def test_it_waits_at_a_target_at_least_the_minimum_time(self):
        p = self.plan()
        p.add((1, 1, "A"))
        p.add((2, 2, "B"))
        self.assertEqual(p.decide(now=100.5, hold_started=100.0), "wait")  # too soon to leave A
        self.assertEqual(p.decide(now=102.1, hold_started=100.0), "next")  # B is waiting and A was shown long enough

    def test_it_stays_while_more_may_come_and_goes_back_only_after_the_last_is_said(self):
        p = self.plan()
        self.assertEqual(p.decide(now=110, hold_started=100), "wait")  # not released: the voice is still talking
        p.release(now=111.0)
        self.assertEqual(p.decide(now=111.2, hold_started=100), "wait")  # a short pause after the last words
        self.assertEqual(p.decide(now=111.7, hold_started=100), "back")

    def test_the_last_target_is_shown_for_the_minimum_time_even_if_speech_ended_at_once(self):
        p = self.plan()
        p.release(now=100.0)
        self.assertEqual(p.decide(now=101.0, hold_started=100.0), "wait")
        self.assertEqual(p.decide(now=102.7, hold_started=100.0), "back")

    def test_cancel_forgets_everything_until_the_next_answer(self):
        p = self.plan()
        p.add((1, 1, "A"))
        p.cancel()
        p.add((2, 2, "B"))  # arrives after the mouse moved: ignored
        self.assertEqual(p.queue, [])
        p.reset()  # a new answer
        p.add((3, 3, "C"))
        self.assertEqual(len(p.queue), 1)

    def test_it_never_stays_forever(self):
        p = self.plan()
        self.assertEqual(p.decide(now=200, hold_started=100), "back")

    def test_adding_a_target_after_release_means_more_is_coming(self):
        p = self.plan()
        p.release(now=100.0)
        p.add((1, 1, "A"))
        self.assertFalse(p.released)


if __name__ == "__main__":
    unittest.main()
