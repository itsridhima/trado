"""Hold the hotkey, speak, release: Trado transcribes, looks at your screen, answers in text and out loud."""

import sys

from trado.audio import Recorder, list_input_devices
from trado.config import load_settings
from trado.engine import Engine
from trado.events import AnswerEnd, Heard, Listening, Notice, Point, Recorded, Say, Sentence, Sorry, Thinking, Transcribing
from trado.hotkey import HoldToTalkHotkey, describe_hotkey
from trado.llm import LlmError, create_llm_provider
from trado.pointing import describe_target
from trado.screen import capture_screen, make_dpi_aware
from trado.sensitive_page import PageGuard
from trado.stt import SttError, create_provider
from trado.tts import NullSpeaker, TtsError, create_speaker


def _beep() -> None:
    """A tiny 'ready, you can talk' sound, so you don't start speaking before the mic is open."""
    try:
        import winsound

        winsound.Beep(1000, 70)
    except Exception:
        pass


def make_printer(show_points: bool = True):
    """The terminal front end: print each message the engine sends, exactly as Trado always has.
    With the glowing cursor on, the cursor shows where Trado points, so the text line is left out."""

    def printer(event) -> None:
        if isinstance(event, Point) and not show_points:
            return
        _print_event(event)

    return printer


def _print_event(event) -> None:
    if isinstance(event, Listening):
        print("Listening... (release the key when done)")
    elif isinstance(event, Recorded):
        print(f"  (recorded {event.seconds:.1f}s, {event.note})")
    elif isinstance(event, Transcribing):
        print("Transcribing...")
    elif isinstance(event, Heard):
        print(f'You said: "{event.text}"')
    elif isinstance(event, Thinking):
        print("Thinking...")
    elif isinstance(event, Say):
        print(f"Trado: {event.text}")
    elif isinstance(event, Sentence):
        print(("" if not event.first else "Trado: ") + event.text + " ", end="", flush=True)
    elif isinstance(event, AnswerEnd):
        print()
    elif isinstance(event, Point):
        print(describe_target(event.target))
    elif isinstance(event, Sorry):
        print(f"\nSorry: {event.message}" if event.mid_answer else f"Sorry: {event.message}")
    elif isinstance(event, Notice):
        print(("\n" if event.leading_newline else "") + event.text)


def _print_where() -> None:
    """`python -m trado --where`: show where the settings come from. Prints no key and no private text."""
    import os
    from pathlib import Path

    from dotenv import dotenv_values

    from trado import config

    print("Trado settings check (nothing secret is shown)")
    print(f"  Python program:        {sys.executable}")
    print(f"  Trado code folder:     {Path(config.__file__).parent}")
    print(f"  TRADO_ENV_FILE set in Windows environment: {os.environ.get('TRADO_ENV_FILE') or 'no'}")
    print(f"  TRADO_HOTKEY set in Windows environment:   {os.environ.get('TRADO_HOTKEY') or 'no'}")
    for label, path in (("private settings file", config.private_env_path()), ("project .env file", config.PROJECT_ROOT / ".env")):
        if path and path.is_file():
            values = dotenv_values(path)
            print(f"  {label}: found at {path}")
            print(f"      TRADO_HOTKEY in it = {values.get('TRADO_HOTKEY')!r}, key filled in = {bool(values.get('GROQ_API_KEY'))}")
        else:
            print(f"  {label}: not found")
    settings = config.load_settings()
    print(f"  Settings file Trado actually uses: {settings.env_file or 'none'}")
    print(f"  Hotkey Trado will use: {describe_hotkey(settings.hotkey)}   (setting text: {settings.hotkey!r})")
    if settings.env_overrides:
        print(f"  Overridden by the Windows environment: {', '.join(settings.env_overrides)}")


def main() -> None:
    if "--mics" in sys.argv:
        print("Microphones Trado can use (put the number or part of the name in TRADO_MIC_DEVICE):")
        for index, name in list_input_devices():
            print(f"  {index}: {name}")
        return
    if "--voices" in sys.argv:
        from trado.tts.windows_sapi import list_voices

        print("Voices Trado can use (put part of the name in TRADO_VOICE):")
        for name in list_voices():
            print(f"  {name}")
        return

    if "--where" in sys.argv:
        _print_where()
        return
    if "--set" in sys.argv:
        from trado.keysetup import set_setting

        position = sys.argv.index("--set")
        argument = sys.argv[position + 1] if position + 1 < len(sys.argv) else ""
        print(set_setting(argument))
        return
    if "--setup" in sys.argv:
        from trado.keysetup import run_setup

        run_setup()
        return

    settings = load_settings()
    app = None
    if settings.cursor:
        try:
            from trado.ui.runner import make_app

            app = make_app()  # Qt first: it sets up per-monitor screen scaling itself
        except Exception as err:
            print(f"(The glowing cursor is not available: {type(err).__name__}. Carrying on with text only.)")
    make_dpi_aware()

    try:
        stt = create_provider(settings)
        llm = create_llm_provider(settings)
        recorder = Recorder(settings.mic_device)
        hotkey_spec = settings.hotkey
    except (SttError, LlmError, ValueError) as err:
        print(f"Setup problem: {err}")
        return

    try:
        speaker = create_speaker(settings)
    except TtsError as err:
        print(f"Voice problem: {err}\n  Carrying on with text only.")
        speaker = NullSpeaker()

    page_guard = PageGuard(settings.sensitive_pages)
    engine = Engine(
        settings, make_printer(show_points=app is None), stt=stt, llm=llm, speaker=speaker, recorder=recorder,
        page_guard=page_guard, capture=capture_screen, beep=_beep,
    )
    height_fix = engine.height_fix
    on_press, on_release = engine.on_press, engine.on_release
    front = None
    if app is not None:
        from trado.ui.runner import CursorFront

        front = CursorFront(app, engine, make_printer(show_points=False))
        on_press = front.wrap_press(on_press)

    try:
        hotkey = HoldToTalkHotkey(hotkey_spec, on_press, on_release)
    except ValueError as err:
        print(f"Setup problem: {err}")
        return

    voice_note = "text only" if isinstance(speaker, NullSpeaker) else f"voice: {settings.tts_voice or 'Windows default'}"
    print("Trado (Round 1: talk, see your screen, answer out loud)")
    print("Educational only, not financial advice. For personal decisions, ask a SEBI-registered adviser.")
    print(f"Hold [{describe_hotkey(hotkey_spec)}] and speak after the beep. Release to ask. Press it again to stop Trado talking. Ctrl+C quits (or Ctrl+Break).")
    print(f"Speech: {settings.stt_model}   AI: {settings.llm_model}   Language: {settings.stt_language or 'auto-detect'}   {voice_note}")
    if settings.send_screen:
        if settings.screen_mode == "auto":
            print("Privacy: your voice is sent to Groq, and so is a screenshot of the screen under your mouse, but only")
            print("         when your question looks like it is about the screen (TRADO_SCREEN_MODE=always sends every time).")
        else:
            print("Privacy: your voice and a screenshot of the screen under your mouse are sent to Groq with every question.")
        print("         Groq's free plan may store this data or use it to improve its services (check Groq's terms;")
        print("         its Zero Data Retention setting is worth switching on). Close anything private first.")
        print("         Set TRADO_SEND_SCREEN=false to turn screenshots off.")
        guard_text = {"ask": "asks you first", "skip": "skips the screenshot", "send": "is OFF"}[settings.sensitive_pages]
        print(f"         Login, KYC, bank and broker pages: Trado {guard_text} (TRADO_SENSITIVE_PAGES=ask|skip|send).")
    else:
        print("Screenshots are OFF (TRADO_SEND_SCREEN=false). Only your question is sent.")
    if front is not None and settings.pointing != "off":
        print("Pointing: when your question is about something on the screen, a glowing cursor flies to it, shows a short")
        print("         label, then comes back (it also comes back if you move the mouse or press the hotkey).")
        print(f"         Screenshots are sent {settings.screen_max_side} pixels wide; height correction for this model: "
              f"{'on' if height_fix else 'off'}.")
    elif settings.pointing == "print":
        print("Pointing (early test): when your question is about something on the screen, Trado prints where it would")
        print("         point. There is no glowing cursor yet. Set TRADO_POINTING=off to hide those lines.")
        print(f"         Screenshots are sent {settings.screen_max_side} pixels wide; height correction for this model: "
              f"{'on' if height_fix else 'off'}.")
    if settings.memory_exchanges:
        print(f"Memory: Trado remembers your last {settings.memory_exchanges} questions while it is open, so follow-ups work.")
        print("        That text is sent to Groq with each new question. Say \"forget that\" to clear it. Never saved to disk.")
    else:
        print("Memory is OFF (TRADO_MEMORY=0): every question is answered on its own.")
    if settings.env_overrides:
        print(f"NOTE: {', '.join(settings.env_overrides)} come(s) from your Windows environment and override your settings file.")
        print("      To use the file instead, remove it from the environment (in PowerShell: Remove-Item Env:NAME).")
    if settings.env_file_synced:
        print("WARNING: your key file is inside a cloud-synced folder (such as OneDrive), so your key may be copied")
        print("         to the cloud. Run  python -m trado --setup  to keep it in a private local folder instead.")
    if front is not None:
        front.run(hotkey)  # the glowing cursor owns the main thread; Ctrl+C ends it
        print("\nBye!")
        speaker.stop()
        hotkey.stop()
        return
    hotkey.start()
    try:
        while hotkey.is_alive():
            hotkey.wait(0.3)  # short waits, so Ctrl+C is noticed within a fraction of a second
    except KeyboardInterrupt:
        print("\nBye!")
        speaker.stop()
        hotkey.stop()


if __name__ == "__main__":
    main()
