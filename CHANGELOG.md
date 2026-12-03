# Changelog

## Unreleased
### A natural-sounding voice (Piper)
- Trado can now speak with Piper, a free neural voice that runs on your PC (nothing is sent anywhere). The default is
  en_GB-jenny_dioco-medium. Sentences are turned into sound a little ahead of time, and the glowing cursor still moves as
  each sentence begins. Choose it with TRADO_TTS=piper; TRADO_PIPER_VOICE picks another voice file from the voices folder.
- If the voice files are missing, Trado says so and uses the Windows voice instead, so it is never silent.
- The voice files (about 63 MB each, from huggingface.co/rhasspy/piper-voices) are not in the repository: the voices folder is
  ignored by git. Starting Trado takes about 3 seconds longer to load the voice.
- `python -m tools.piper_samples` plays every voice in the folder; `python -m tools.voice_samples` plays the Windows ones.

### More exact pointing: a close-up second look
- After the AI says where something is, Trado cuts a piece of the real screen around that spot (about a quarter of the
  screen's width), enlarges it and asks the AI again where the thing is inside it. The answer replaces the first guess, so
  the cursor lands closer and is less likely to land on a neighbouring item. On a fake chart the miss for a thin candle wick went
  from 18 to 9 pixels, and other parts of the same chart were 4 to 8 pixels off in an earlier test.
- Limits, honestly: each close-up costs about 2 thousand free tokens, and Groq's free plan allows about 7 thousand a minute,
  so only the first two things in an answer get one, and a close-up that has to wait too long is skipped (the first guess is
  used). Switch it off with TRADO_POINT_REFINE=false. The close-up image is kept in memory only, like the screenshot.
- A grid with numbers on the screenshot and a bigger screenshot were also tried; neither helped (the AI snapped to the grid lines).
- Not yet tested on your real screen.

### Teaching a figure or a formula (step 2 of the pointing upgrade)
- Trado now explains a figure part by part while pointing (a candlestick's body and wicks, volume bars, an order book's bid,
  ask and gap, a profit and loss table), and says trading formulas in plain words, pointing at each number it names
  (profit or loss, percentage change, price to earnings ratio).
- Formula symbols such as times, divide, minus, equals and percent are spoken as words by the voice.
- It never calls a point or line a target, support, resistance, or a place to enter or exit.
- Three new guardrail questions (36 to 38). Not yet tested by voice.

### Pointing at several things, one after another (step 1 of the pointing upgrade)
- Ask about several things at once ("explain head and shoulders and the bearish flag") and the cursor now visits each one in
  order, flying there as Trado starts explaining it, staying while it explains, then going back after the last one.
  Before, the AI gave one pointer at the end and the cursor flew once.
- The AI puts a hidden pointer tag before the sentence about each thing (up to 6 per answer). Trado hides every tag, checks
  each one, and keeps them in order. If you ask about something that is not on the screen, it says so and doesn't point.
- The Windows voice now says exactly when each sentence starts, so the cursor moves in time with the words.
- New `python -m tools.run_multi_pointing_test`: a fake page, one question about three items and one about a button that
  isn't there (about 7 thousand free tokens).
### The glowing cursor now points for real
- When your question is about something on the screen, the glowing cursor now flies to it, shows a short label for a few
  seconds, then comes back. It also comes back if you move the mouse a long way or press the hotkey again.
  It is see-through, never takes a click, never takes keyboard focus, and is left out of Trado's own screenshots.
- The cursor arrow follows your mouse while Trado is running. `TRADO_CURSOR=false` turns the cursor off (text only).
- Works on scaled screens (for example 125%) and picks the right monitor on multi-monitor setups.
### Engine split (no change for you; prepares the app version)
- The question flow (record, transcribe, screenshot, answer, speak, point, remember) moved out of `trado/main.py` into
  `trado/engine.py`. It no longer prints; it announces events (`trado/events.py`) and a front end decides what to do with them.
  The terminal front end prints them exactly as before. The app version (next) will use the same engine.
### Round 2, step 4 (first half): the app look, as separate test windows (not connected to the AI yet)
- New `design/panel-mockup.html`: the approved design (a thin line at the top of the screen that opens a small panel).
- New top panel prototype (`python -m tools.run_panel_prototype`): a thin line at the top-centre that opens a small panel when
  clicked; it never takes keyboard focus and closes on a click outside it.
- New glowing cursor prototype (`python -m tools.run_cursor_prototype --demo`): a see-through, click-through window that follows
  the mouse and flies to a screen point with a label. `--selftest` checks that it stays out of screenshots.
- Added PySide6 (Qt, LGPL) for these windows. Trado still runs in the terminal; wiring the panel and cursor into the real
  app is the next step.
### Round 2, step 3 (first half): pointing, printed targets only
- The AI now ends screen answers with a hidden tag like `[POINT:784,490:Quantity box]`. Trado hides the tag from the screen, the
  voice and the memory, checks it (whole numbers only, clamped to the screen, label cleaned, anything odd is ignored), turns it
  into a real screen position (including shrunk screenshots and multi-monitor setups) and prints where it would point.
  There is no glowing cursor yet. `TRADO_POINTING=off` hides the printed lines.
- New `python -m tools.run_pointing_test`: draws a fake broker page with known positions and measures how accurately the AI
  points, including whether it uses real pixels or a 0-1000 scale.
- Screen capture now reports its size and monitor position; the AI is told the screenshot's size.
- First real calibration: the free AI model's positions were about 62% of the true height (consistently) and partly off
  sideways, so pointing is not yet reliable. A smaller picture (1008 wide) fixed the sideways error. Re-scoring both real runs
  shows the AI's up-and-down number is too small by height/width; multiplying it by width/height puts all 12 answers inside the
  right boxes. A third run on a 16:9 page confirmed it (6 of 6, typical miss 16 pixels; the AI's height numbers were 0.56 of the
  truth, exactly 567/1008), ruling out a constant factor.
- The daily-usage warning now counts estimated TOKENS (about 200,000 a day on the free plan) instead of requests, so it warns in time.
  The test tools say what a run will cost and stop at once when the daily allowance is gone; the pointing test now reports
  INCOMPLETE (not a false verdict) when some questions failed.
- Trado now sends screenshots 1008 pixels wide (`TRADO_SCREEN_MAX_SIDE`) and corrects the AI's up-and-down pointer number by
  width/height for models known to need it (`TRADO_POINT_FIX=auto|aspect|none`; auto = the default model). The calibration tool
  now also scores answers through Trado's own pointing code.
- Rule checker fixes (two false alarms), a new check that fails any reply telling you to tap/click/press a buy or confirm
  button, and two new guardrail questions about buttons. The prompt now says plainly never to tell you to press a button.
### Round 2, step 1: short memory
- Trado remembers your last 5 questions and answers (text only, in memory only) so follow-ups like "and what does that mean?"
  work. Say "forget that" to clear it; `TRADO_MEMORY=0` turns it off. See the privacy notes in README.md and SECURITY.md.
- New end-to-end tests that run the real app flow with a fake microphone, AI and voice.
- When the free limit is full, Trado now waits up to a minute and says so, instead of refusing; pressing the hotkey cancels
  the wait and nothing is sent.
- "I didn't catch that" replies are no longer remembered, and asking about a cleared conversation now gets a clear answer.
- Screenshots are now sent only when your question looks like it is about the screen ("What is a SIP?" goes without one; "what am I
  looking at?" sends one; when unsure it sends one). `TRADO_SCREEN_MODE=always` restores the old behaviour. About three times as many
  questions fit in the free per-minute limit, and less of your screen is sent to Groq.
- Waits shorter than 2 seconds are silent (no more "waiting about 0 seconds").

### Security hardening (see SECURITY.md)
- Key file now lives in a private local folder first (`python -m trado --setup`), with a warning if it is in a synced folder.
- Private-looking details (PAN, Aadhaar, card, phone, email/UPI, OTP, password) are hidden before the AI sees them and in its answers.
- A Yes/No box appears before a screenshot of a login, KYC, bank or broker page is sent.
- Stronger protection against instructions hidden in screenshots, plus `python -m tools.run_injection` to test it.
- Low security findings fixed: terminal control codes and key-like text are cleaned from untrusted messages, the settings
  object hides the key, the hotkey ignores unrelated keys, client-side rate limits and daily-limit warnings, pinned
  dependency versions, a commit-time secret check (`git config core.hooksPath .githooks`), a tighter `.gitignore`,
  and clearer privacy wording.
- Libraries scanned with `pip-audit` on 2026-11-13: no known vulnerabilities (after upgrading pip to 26.3). See SECURITY.md.
- New helper commands: `python -m trado --where` (which settings file is used) and `--set NAME=value` (change a setting safely).
- The default hotkey is now Ctrl + Left Alt (it was F9 in v0.1). Set `TRADO_HOTKEY=f9` to go back.

## v0.1 (2026-11-13): early preview, "basic Trado"
- Hold a global hotkey (default F9), speak, release.
- Speech to text with Whisper large-v3 on Groq (English by default), with a clear-speech check,
  a silence gate, a ready beep and volume feedback.
- Captures the screen under your mouse (in memory only) and streams an answer from a vision AI.
- Speaks the answer sentence by sentence with the built-in Windows voice; press the hotkey to interrupt.
- Product rules built into the system prompt, plus a rule checker and runner
  (`python -m tools.run_guardrails`) over 33 test questions.
- Plain-words handling of rate limits and errors.
- Not yet: memory, pointing cursor, knowledge base, tray icon, setup screen, installer.
