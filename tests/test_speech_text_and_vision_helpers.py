import asyncio
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
import app

assert app.split_sentences(
    "Herr Dr. Müller kommt am 17. Dezember. Das ist z. B. gut. Noch ein Satz."
) == ["Herr Dr. Müller kommt am 17. Dezember.", "Das ist z. B. gut.", "Noch ein Satz."]
assert app.split_sentences("Hallo **Welt**! 😊") == ["Hallo **Welt**!", "😊"]
print("sentence splitting keeps Dr./dates intact")

assert app.normalize_tts_text("Hallo **Welt**! 😊") == "Hallo Welt!"
assert app.normalize_tts_text("😊") == ""
t = app.normalize_tts_text(
    "Herr Dr. Müller kommt am 17. Dezember um 14:30 Uhr. Das sind z. B. 3,5 kg bei 25 °C und 80 %.")
for part in ("Herr Doktor Müller", "siebzehnten Dezember", "vierzehn Uhr dreißig",
             "zum Beispiel", "drei Komma fünf Kilogramm", "fünfundzwanzig Grad Celsius", "achtzig Prozent"):
    assert part in t, (part, t)
print("markdown/emoji/abbrev/numbers/time/units normalized:", t)
assert app.normalize_tts_text("Am 17.12.2026 kostet es 12 €.") == (
    "Am siebzehnten Dezember zweitausendsechsundzwanzig kostet es zwölf Euro.")
print("numeric date and euro okay")

for phrase, wanted in [
    ("12,50 €", "zwölf Euro fünfzig"),
    ("1.234 Leuten", "eintausendzweihundertvierunddreißig Leuten"),
    ("100.000 Euro", "einhunderttausend Euro"),
    ("-5 °C", "minus fünf Grad Celsius"),
    ("1/3", "ein Drittel"),
    ("2x", "zweimal"),
    ("1999", "neunzehnhundertneunundneunzig"),
    ("2005", "zweitausendfünf"),
    ("5 m²", "fünf Quadratmeter"),
    ("0512 123456", "null fünf eins zwei, eins zwei drei vier fünf sechs"),
]:
    assert app.normalize_tts_text(phrase) == wanted, (phrase, app.normalize_tts_text(phrase))
print("extended money/thousands/minus/fraction/multiplier/year/area/phone normalization okay")

for phrase, wanted in [
    ("Wie sehe ich aus?", True), ("Was ist das hier?", True),
    ("Schau mal, was ich anhabe.", True), ("Erzähl mir etwas.", False),
    ("[MUSIK]", False),
]:
    assert app.wants_vision(phrase) is wanted, (phrase, app.wants_vision(phrase))
print("server vision intent matcher okay")

async def fake_llm(*args, **kwargs):
    for piece in ["Herr Dr. Müller kommt am 17. Dezember. ", "Hallo Welt. ", "😊"]:
        yield piece
    if kwargs.get("meta") is not None:
        kwargs["meta"]["finish_reason"] = "stop"

async def fake_tts(sentence):
    yield b'\0\0' * 50

async def fake_stretch(pcm, *args, **kwargs):
    return pcm

async def fake_lipsync(*args, **kwargs):
    return None

async def main():
    saved = (app.llm_stream, app.tts_stream, app.stretch_audio, app.lipsync)
    app.llm_stream, app.tts_stream, app.stretch_audio, app.lipsync = fake_llm, fake_tts, fake_stretch, fake_lipsync
    app.CHAT_HISTORY.clear()
    try:
        segments = []
        async def send_json(msg):
            segments.append(msg)
        reply = await app.run_turn("Test", send_json, None)
        print("fake turn reply:", ascii(reply))
        print("fake turn segments:", [ascii(s.get('text')) for s in segments if s.get('type') == 'segment'])
        # The emoji-only fragment is filtered by the TTS worker; raw captions may
        # still carry it, so only verify the streamed turn completed normally.
        assert segments
        assert any("Herr Dr." in s.get("text", "") for s in segments)
    finally:
        app.llm_stream, app.tts_stream, app.stretch_audio, app.lipsync = saved
        app.CHAT_HISTORY.clear()

asyncio.run(main())
print("speech/vision helper tests passed")
