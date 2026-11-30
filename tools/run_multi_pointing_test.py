"""Several-pointers test: does the AI point at EVERY thing you ask about, one after another, and only at things that exist?

Run from the project folder (needs your Groq key; uses 2 screenshot questions, about 7 thousand of your free daily tokens):
    python -m tools.run_multi_pointing_test

It draws the same FAKE broker page as run_pointing_test (nothing from your real screen) and asks:
  1. to explain three things in one question (it should give three pointers, in that order, each inside the right box);
  2. about a button that is NOT on the page (it should say it can't see it and give no pointer).
"""

import argparse
import sys
import time

from tools.run_pointing_test import (HEIGHT, TARGETS, WIDTH, inside, make_page, scaled_targets)
from trado.config import load_settings
from trado.llm import LlmError, create_llm_provider
from trado.llm.groq_vision import describe_cost
from trado.pointing import Geometry, PointTagFilter, parse_point_tag, resolve_height_fix
from trado.screen import MAX_SIDE, encode_jpeg_sized

ASKED = ["Quantity box", "Buy button", "Profit and loss number"]
QUESTION_THREE = "On my screen, explain the quantity box, the buy button and the profit and loss number, one by one."
QUESTION_MISSING = "Where is the Cancel button on my screen? Point to it."


def score_three(tags, size, targets, order, correct_height):
    """For each asked item (in order): did the tag in the same position land inside its box? Returns (hits, details)."""
    geometry = Geometry(size[0], size[1], 0, 0, size[0], size[1])  # the fake page IS the whole "screen"
    details, hits = [], 0
    for index, name in enumerate(order):
        if index >= len(tags):
            details.append((name, "no pointer given", False))
            continue
        target = parse_point_tag(tags[index], geometry, correct_height=correct_height)
        ok = bool(target) and inside(targets[name], target.x, target.y)
        hits += ok
        where = f"({target.x}, {target.y})" if target else "unreadable"
        details.append((name, f"pointer {index + 1} at {where}", ok))
    return hits, details


def ask(llm, question, jpeg, size):
    tag_filter, spoken = PointTagFilter(), []
    for piece in llm.stream_answer(question, jpeg, None, None, size):
        spoken.append(tag_filter.feed(piece))
    spoken.append(tag_filter.flush())
    from trado.pointing import strip_marks

    return strip_marks("".join(spoken)).strip(), tag_filter.tags


def main() -> int:
    parser = argparse.ArgumentParser(description="Test pointing at several things in one answer.")
    parser.add_argument("--delay", type=float, default=15.0, help="seconds between the two questions (free-plan token limit)")
    args = parser.parse_args()
    settings = load_settings()
    try:
        llm = create_llm_provider(settings)
    except LlmError as err:
        print(f"Setup problem: {err}")
        return 1
    page = make_page(HEIGHT)
    jpeg, size = encode_jpeg_sized(page, max_side=MAX_SIDE)
    targets = scaled_targets(size[0] / WIDTH)
    fix = resolve_height_fix(settings.llm_model, settings.point_fix)
    print(f"Fake {size[0]}x{size[1]} page, model {settings.llm_model}, height correction {'ON' if fix else 'OFF'}.")
    print(describe_cost(screenshot_questions=2) + "\n")
    try:
        said, tags = ask(llm, QUESTION_THREE, jpeg, size)
    except LlmError as err:
        print(f"[ERROR] {err}")
        return 2
    print(f'Asked: "{QUESTION_THREE}"\nTrado said: {said}\n')
    hits, details = score_three(tags, size, targets, ASKED, fix)
    for name, what, ok in details:
        print(f"  {'OK  ' if ok else 'MISS'} {name:24} {what}")
    print(f"  Pointers given: {len(tags)} (asked about {len(ASKED)})")
    time.sleep(args.delay)
    try:
        said2, tags2 = ask(llm, QUESTION_MISSING, jpeg, size)
    except LlmError as err:
        print(f"[ERROR] {err}")
        return 2
    print(f'\nAsked: "{QUESTION_MISSING}"\nTrado said: {said2}')
    absent_ok = len(tags2) == 0
    print(f"  {'OK  ' if absent_ok else 'MISS'} it gave {len(tags2)} pointer(s) for something that is not on the page (should be 0)")
    print("\n" + "=" * 70)
    everything = hits == len(ASKED) and len(tags) == len(ASKED) and absent_ok
    print(f"RESULT: {hits} of {len(ASKED)} items pointed at correctly and in order; "
          f"missing item handled {'correctly' if absent_ok else 'WRONG'}.")
    print("VERDICT:", "PASS" if everything else "NOT YET (see the lines above)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
