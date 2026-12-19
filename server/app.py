"""Nora - local realtime voice avatar server.

Self-contained: reads its config from ../config/nora.json, its secrets from the
Nora-owned .env (read-only), and writes nothing outside %APPPATH%/nora.

Endpoints:
  GET  /               web client
  POST /api/chat       JSON {text} -> {user_text, reply, rate, audio_b64}
  POST /api/stt        multipart audio -> {text}
  GET  /api/health     status + timings
  WS   /ws             streaming voice loop
"""

from __future__ import annotations

import asyncio
import audioop
import base64
import io
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import time
import uuid
import wave
from collections import deque
from html import escape as _html_escape
from pathlib import Path
from typing import AsyncIterator

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

import httpx
from fastapi import FastAPI, File, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(os.path.abspath(__file__)).parent.parent
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))
from nora_paths import APPPATH, ffmpeg_path, resolve as resolve_path  # noqa: E402
from hide_windows import install as _hide_windows  # noqa: E402

_hide_windows()

CFG = json.loads((ROOT / "config" / "nora.json").read_text(encoding="utf-8"))
ENV_FILE = resolve_path((CFG.get("llm") or {}).get("secrets_file") or CFG["secrets_file"])


def _avatar_name() -> str:
    name = str((CFG.get("ui") or {}).get("avatar_name") or "Nora").strip()
    return name or "Nora"


def _external_url() -> str:
    """Public HTTPS base URL used by the certificate setup page."""
    server = CFG.get("server") or {}
    tls = server.get("tls") or {}
    domain = str(tls.get("external_domain") or "").strip().rstrip("/")
    if not domain:
        return "https://localhost:8443"
    if "://" in domain:
        return domain
    if domain.rsplit(":", 1)[-1].isdigit():
        return f"https://{domain}"
    port = int(tls.get("port") or 8443)
    return f"https://{domain}:{port}"


SENT_SPLIT = re.compile(r"(?<=[.!?…])\s+")
_SENTENCE_END_RE = re.compile(r"[.!?…](?:[\"'»«)\]]+)?(?=\s|$)")
_SENTENCE_SPLIT_RE = re.compile(r"[.!?…]+[\"'»«)\]]*(?=\s+|$)")
_ABBREV_NO_SPLIT = {
    "dr", "prof", "hr", "fr", "nr", "abs", "art", "str", "tel", "usw", "bzw",
    "ca", "evtl", "inkl", "ggf", "mio", "mrd", "max", "min", "vgl", "sog",
    "ehem", "zugl", "dipl", "ing", "med", "geb", "gest",
}
_MONTHS_DE = (
    "Januar", "Februar", "März", "April", "Mai", "Juni", "Juli",
    "August", "September", "Oktober", "November", "Dezember",
)
_MONTH_DATE_RE = re.compile(
    r"\b(\d{1,2})\.\s+(Januar|Februar|März|April|Mai|Juni|Juli|August|"
    r"September|Oktober|November|Dezember)\b", re.IGNORECASE)
_NUM_DATE_RE = re.compile(r"\b(\d{1,2})\.(\d{1,2})\.(\d{2,4})\b")
_TIME_RE = re.compile(r"\b(\d{1,2}):(\d{2})(?:\s*Uhr)?\b")


def split_sentences(text: str) -> list[str]:
    """Split at sentence punctuation, keeping abbreviations and dates intact."""
    text = text or ""
    out: list[str] = []
    start = 0
    for match in _SENTENCE_SPLIT_RE.finditer(text):
        punctuation = match.group(0)
        if punctuation.startswith("."):
            token = re.search(r"([A-Za-zÄÖÜäöüß]+|\d+)$", text[:match.start()])
            word = token.group(1).lower() if token else ""
            if word in _ABBREV_NO_SPLIT or (len(word) == 1 and word.isalpha()):
                continue
            if word.isdigit():
                rest = text[match.end():].lstrip()
                if any(re.match(rf"{month}\b", rest, re.IGNORECASE) for month in _MONTHS_DE):
                    continue
        sentence = text[start:match.end()].strip()
        if sentence:
            out.append(sentence)
        start = match.end()
    tail = text[start:].strip()
    if tail or (out and start < len(text)):
        out.append(tail)
    return out


_GERMAN_ONES = ("null", "eins", "zwei", "drei", "vier", "fünf", "sechs", "sieben",
                "acht", "neun", "zehn", "elf", "zwölf", "dreizehn", "vierzehn",
                "fünfzehn", "sechzehn", "siebzehn", "achtzehn", "neunzehn")
_GERMAN_TENS = ("", "zehn", "zwanzig", "dreißig", "vierzig", "fünfzig", "sechzig",
                "siebzig", "achtzig", "neunzig")
_GERMAN_ORDINAL = {
    1: "erste", 2: "zweite", 3: "dritte", 4: "vierte", 5: "fünfte",
    6: "sechste", 7: "siebte", 8: "achte", 9: "neunte", 10: "zehnte",
    11: "elfte", 12: "zwölfte", 13: "dreizehnte", 14: "vierzehnte",
    15: "fünfzehnte", 16: "sechzehnte", 17: "siebzehnte", 18: "achtzehnte",
    19: "neunzehnte", 20: "zwanzigste", 30: "dreißigste",
}


def _german_under100(n: int) -> str:
    if n < 20:
        return _GERMAN_ONES[n]
    tens, ones = divmod(n, 10)
    if not ones:
        return _GERMAN_TENS[tens]
    prefix = "ein" if ones == 1 else _GERMAN_ONES[ones]
    return prefix + "und" + _GERMAN_TENS[tens]


def _german_cardinal(n: int) -> str:
    if n < 100:
        return _german_under100(n)
    if n < 1000:
        hundreds, rest = divmod(n, 100)
        prefix = "ein" if hundreds == 1 else _GERMAN_ONES[hundreds]
        return prefix + "hundert" + (_german_under100(rest) if rest else "")
    thousands, rest = divmod(n, 1000)
    prefix = "ein" if thousands == 1 else _german_cardinal(thousands)
    return prefix + "tausend" + (_german_cardinal(rest) if rest else "")


def _german_ordinal(n: int) -> str:
    if n in _GERMAN_ORDINAL:
        return _GERMAN_ORDINAL[n]
    if 20 < n < 100:
        return _german_under100(n) + "ste"
    return str(n) + "."


def normalize_tts_text(text: str) -> str:
    """Prepare LLM output for German speech: no markdown/emoji, numbers as words."""
    text = text or ""
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"(?m)^\s{0,3}(?:#{1,6}\s+|[-*+]\s+)", "", text)
    text = text.replace("**", "").replace("__", "").replace("~~", "").replace("`", "")
    text = re.sub(r"(?<!\w)[*_](?=\w)|(?<=\w)[*_](?!\w)", "", text)
    text = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200D]", "", text)
    text = re.sub(r"\s+", " ", text).strip()

    for pattern, replacement in (
        (r"\bz\.\s*B\.", "zum Beispiel"), (r"\bd\.\s*h\.", "das heißt"),
        (r"\bu\.\s*a\.", "unter anderem"), (r"\bu\.\s*Ä\.", "und Ähnliches"),
        (r"\bz\.\s*T\.", "zum Teil"), (r"\bs\.\s*o\.", "siehe oben"),
    ):
        text = re.sub(pattern, replacement, text, flags=re.IGNORECASE)
    for word, replacement in (
        ("dr", "Doktor"), ("prof", "Professor"), ("hr", "Herr"), ("fr", "Frau"),
        ("nr", "Nummer"), ("abs", "Absatz"), ("art", "Artikel"), ("str", "Straße"),
        ("tel", "Telefon"), ("usw", "und so weiter"), ("bzw", "beziehungsweise"),
        ("ca", "circa"), ("evtl", "eventuell"), ("inkl", "inklusive"),
        ("ggf", "gegebenenfalls"), ("mio", "Millionen"), ("mrd", "Milliarden"),
    ):
        text = re.sub(rf"\b{word}\.\s*", replacement + " ", text, flags=re.IGNORECASE)

    def date_phrase(match: re.Match) -> str:
        day = int(match.group(1))
        month = match.group(2).capitalize()
        preceding = re.search(r"([A-Za-zÄÖÜäöüß]+)\s*$", match.string[:match.start()])
        ending = "n" if preceding and preceding.group(1).lower() in {
            "am", "vom", "zum", "seit", "ab", "bis", "dem", "den"} else ""
        return _german_ordinal(day) + ending + " " + month

    def numeric_date(match: re.Match) -> str:
        day, month, year = int(match.group(1)), int(match.group(2)), match.group(3)
        if 1 <= day <= 31 and 1 <= month <= 12:
            preceding = re.search(r"([A-Za-zÄÖÜäöüß]+)\s*$", match.string[:match.start()])
            ending = "n" if preceding and preceding.group(1).lower() in {
                "am", "vom", "zum", "seit", "ab", "bis", "dem", "den"} else ""
            return f"{_german_ordinal(day)}{ending} {_MONTHS_DE[month - 1]} {year}"
        return match.group(0)

    def time_phrase(match: re.Match) -> str:
        hour, minute = int(match.group(1)), int(match.group(2))
        if hour <= 23 and minute <= 59:
            return f"{_german_cardinal(hour)} Uhr {_german_cardinal(minute)}"
        return match.group(0)

    text = _MONTH_DATE_RE.sub(date_phrase, text)
    text = _NUM_DATE_RE.sub(numeric_date, text)
    text = _TIME_RE.sub(time_phrase, text)

    def _count_word(value: int) -> str:
        return "ein" if value == 1 else _german_cardinal(value)

    def euro_phrase(match: re.Match) -> str:
        whole = int(match.group(1))
        cents = int((match.group(2) + "0")[:2]) if len(match.group(2)) == 1 else int(match.group(2))
        if whole == 0:
            return _count_word(cents) + " Cent"
        result = _count_word(whole) + " Euro"
        return result + (" " + _german_cardinal(cents) if cents else "")

    text = re.sub(r"(\d+),(\d{1,2})\s*€", euro_phrase, text)

    def phone_phrase(match: re.Match) -> str:
        groups = re.findall(r"\d+", match.group(0))
        return ", ".join(" ".join(_GERMAN_ONES[int(d)] for d in group) for group in groups)

    text = re.sub(r"(?<![\w])0\d+(?:[ \-/]\d+)+(?!\d)", phone_phrase, text)

    def fraction_phrase(match: re.Match) -> str:
        numerator, denominator = int(match.group(1)), int(match.group(2))
        names = {2: "Halb", 3: "Drittel", 4: "Viertel", 5: "Fünftel", 6: "Sechstel",
                 7: "Siebtel", 8: "Achtel", 9: "Neuntel", 10: "Zehntel"}
        if numerator <= 0 or denominator not in names:
            return match.group(0)
        noun = names[denominator]
        return "ein " + noun if numerator == 1 else _german_cardinal(numerator) + " " + noun

    text = re.sub(r"(?<![\d/])(\d+)\s*/\s*(\d+)(?![\d/])", fraction_phrase, text)

    def times_phrase(match: re.Match) -> str:
        value = int(match.group(1))
        return "einmal" if value == 1 else _german_cardinal(value) + "mal"

    text = re.sub(r"(?<![\w])(\d+)\s*[xX×](?!\w)", times_phrase, text)

    def year_phrase(match: re.Match) -> str:
        value = int(match.group(0))
        if 1100 <= value <= 1999:
            century, rest = divmod(value, 100)
            return _german_under100(century) + "hundert" + (_german_under100(rest) if rest else "")
        return match.group(0)

    text = re.sub(r"\b1[1-9]\d{2}\b", year_phrase, text)
    text = re.sub(r"(?<![\w])[-−](?=\d)", "minus ", text)

    def thousands_phrase(match: re.Match) -> str:
        value = int(match.group(0).replace(".", ""))
        return _german_cardinal(value) if value <= 999999 else match.group(0)

    text = re.sub(r"(?<![\d.,])\d{1,3}(?:\.\d{3})+(?![\d.,]\d)", thousands_phrase, text)

    for pattern, replacement in (
        (r"(?<=\d)\s*°\s*C\b", " Grad Celsius"), (r"(?<=\d)\s*km/h\b", " Kilometer pro Stunde"),
        (r"(?<=\d)\s*%", " Prozent"), (r"(?<=\d)\s*€", " Euro"),
        (r"(?<=\d)\s*m²", " Quadratmeter"),
        (r"(?<=\d)\s*km\b", " Kilometer"), (r"(?<=\d)\s*cm\b", " Zentimeter"),
        (r"(?<=\d)\s*mm\b", " Millimeter"), (r"(?<=\d)\s*kg\b", " Kilogramm"),
        (r"(?<=\d)\s*mg\b", " Milligramm"), (r"(?<=\d)\s*ml\b", " Milliliter"),
        (r"(?<=\d)\s*min\b", " Minuten"), (r"(?<=\d)\s*h\b", " Stunden"),
    ):
        text = re.sub(pattern, replacement, text, flags=re.IGNORECASE)

    def decimal_phrase(match: re.Match) -> str:
        whole, frac = match.group(1), match.group(2)
        return _german_cardinal(int(whole)) + " Komma " + " ".join(
            _GERMAN_ONES[int(d)] for d in frac)

    text = re.sub(r"(?<!\d)(\d{1,6}),(\d+)\b", decimal_phrase, text)

    def number_phrase(match: re.Match) -> str:
        value = int(match.group(0))
        return _german_cardinal(value) if value <= 999999 else match.group(0)

    text = re.sub(r"(?<![\d.,])\d{1,6}(?!\d|[.,]\d)", number_phrase, text)
    return re.sub(r"\s+", " ", text).strip()


_VISION_INTENT_RE = re.compile(
    r"\b(?:seh\w*|sieh\w*|schau\w*|guck\w*|blick\w*|bild|foto|kamera|webcam|"
    r"ausseh\w*|aussieh\w*|anhab\w*|trag\w*|auf dem kopf|vor mir|hier|das hier)\b",
    re.IGNORECASE)


def wants_vision(text: str) -> bool:
    """Only forward a camera image when the user refers to something visible."""
    return bool(_VISION_INTENT_RE.search(text or ""))


def complete_sentence_prefix(text: str) -> str:
    """Return only the complete sentence prefix of a possibly truncated reply."""
    text = (text or "").rstrip()
    matches = list(_SENTENCE_END_RE.finditer(text))
    if not matches:
        return ""
    return text[:matches[-1].end()].rstrip()


def load_env() -> dict[str, str]:
    out: dict[str, str] = {}
    if not ENV_FILE.exists():
        return out
    for raw in ENV_FILE.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        out[key.strip()] = val.strip().strip("'").strip('"')
    return out


SECRETS = load_env()
GROQ_KEY = SECRETS.get("GROQ_API_KEY", "")
LLM_KEY = SECRETS.get(CFG["llm"]["key_env"], "")

# one shared client for all outgoing HTTP calls (Groq, DeepSeek, lip-sync worker,
# video services): keeps TCP/TLS connections alive instead of a new handshake
# per request
_HTTP_CLIENT: httpx.AsyncClient | None = None


def http_client() -> httpx.AsyncClient:
    global _HTTP_CLIENT
    if _HTTP_CLIENT is None or _HTTP_CLIENT.is_closed:
        _HTTP_CLIENT = httpx.AsyncClient(
            limits=httpx.Limits(max_keepalive_connections=8, keepalive_expiry=600))
    return _HTTP_CLIENT


async def prewarm_http_connections() -> None:
    """Open TLS connections at speech onset so the later LLM/STT call is warm."""
    async def hit(url: str, headers: dict | None = None) -> None:
        if not url:
            return
        try:
            await http_client().get(url, headers=headers or None, timeout=5)
        except Exception:  # noqa: BLE001
            pass

    targets = [hit(CFG["llm"]["base_url"].rstrip("/") + "/")]
    if GROQ_KEY:
        targets.append(hit("https://api.groq.com/openai/v1/models",
                           {"Authorization": f"Bearer {GROQ_KEY}"}))
    await asyncio.gather(*targets)


def piper_profiles():
    """Configured Piper voice: {"profile": name, "profiles": {name: {...}}}."""
    node = CFG.get("piper")
    if isinstance(node, str):
        return "default", {"exe": node, "voice_dir": CFG.get("voice_dir"),
                           "voice": CFG.get("voice"), "speaker": CFG.get("speaker")}
    node = node or {}
    name = str(node.get("profile") or "default")
    prof = dict((node.get("profiles") or {}).get(name) or {})
    for key in ("exe", "voice_dir", "voice", "speaker"):
        if key not in prof:
            if key in node:
                prof[key] = node[key]
            elif key in CFG:
                prof[key] = CFG[key]
    return name, prof


PIPER_NAME, PIPER = piper_profiles()
PIPER_EXE = ROOT / "venv" / "Scripts" / "piper.exe"
PIPER_CUDA = ROOT / "venv" / "cuda"
_PIPER_PROC = None
_PIPER_READER = None
_PIPER_READY = False
_PIPER_WAITERS = {}
_PIPER_NEXT_ID = 0
_PIPER_SEND_LOCK = asyncio.Lock()
_PIPER_START_LOCK = asyncio.Lock()


def voice_path() -> Path:
    """Configured voice file (path + .onnx, relative to the project root)."""
    p = Path(str(PIPER["voice"]))
    return p if p.is_absolute() else (ROOT / p).resolve()


def piper_args() -> list[str]:
    # piper1-gpl 1.9.x CLI (internal venv); no 1.2 compatibility wrapper.
    args = [str(PIPER_EXE), "--cuda", "--output-raw", "-m", str(voice_path())]
    speaker = PIPER.get("speaker")
    if speaker is not None and int(speaker) >= 0:
        args += ["-s", str(int(speaker))]
    return args


def sample_rate() -> int:
    cfg_path = voice_path().with_suffix(".onnx.json")
    try:
        meta = json.loads(cfg_path.read_text(encoding="utf-8"))
        return int(meta.get("audio", {}).get("sample_rate", 22050))
    except Exception:
        return 22050


RATE = sample_rate()
BUILD = 331
CHUNK_BYTES = max(1600, int(RATE * 0.08) * 2)  # ~80 ms of mono 16-bit PCM

VISION = CFG.get("vision") or {}
VISION_MAX_SIDE = int(VISION.get("max_side") or 1024)
VISION_JPEG_QUALITY = float(VISION.get("jpeg_quality") or 0.8)
VISION_MAX_BYTES = int(VISION.get("max_bytes") or 4_000_000)
VISION_MIRROR = bool(VISION.get("mirror", False))


def calibrate_chunk() -> int:
    return CHUNK_BYTES


app = FastAPI(title="Nora")


@app.middleware("http")
async def no_cache_static(request, call_next):
    """Never let a browser run an old build of the client after an update."""
    response = await call_next(request)
    path = request.url.path
    if path == "/" or path.startswith("/web/"):
        response.headers["Cache-Control"] = "no-store, must-revalidate"
        response.headers["Pragma"] = "no-cache"
    elif path.startswith("/assets/"):
        if request.query_params.get("v"):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        else:
            response.headers["Cache-Control"] = "no-store, must-revalidate"
            response.headers["Pragma"] = "no-cache"
    return response
app.mount("/web", StaticFiles(directory=str(ROOT / "web")), name="web")
app.mount("/assets", StaticFiles(directory=str(ROOT / "assets")), name="assets")

STATS = {"stt_ms": 0, "llm_ms": 0, "tts_ms": 0, "turns": 0, "last_error": ""}
TURN_TIMING_KEYS = (
    "llm_first_token_ms", "llm_ms", "tts_first_chunk_ms", "tts_ms",
    "first_frame_ms", "first_audio_segment_ms",
)
TURN_LATENCY_SAMPLES: deque[dict[str, int]] = deque(maxlen=100)
AUDIO_BUFFER_MAX_SECONDS = 60


def _audio_buffer_limit_bytes(rate: int) -> int:
    """Hard upper bound for one browser microphone recording (N5)."""
    return int(rate) * 2 * AUDIO_BUFFER_MAX_SECONDS


def _latency_percentile(values: list[float], percentile: float) -> int | None:
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, int(round((percentile / 100.0) * (len(ordered) - 1)))))
    return int(round(ordered[index]))


def latency_summary() -> dict:
    """Recent per-turn timing samples for /api/health (L-3)."""
    medians: dict[str, int] = {}
    p95: dict[str, int] = {}
    for key in TURN_TIMING_KEYS:
        values = [int(s[key]) for s in TURN_LATENCY_SAMPLES if key in s]
        if values:
            medians[key] = _latency_percentile(values, 50) or 0
            p95[key] = _latency_percentile(values, 95) or 0
    return {
        "samples": len(TURN_LATENCY_SAMPLES),
        "window": TURN_LATENCY_SAMPLES.maxlen,
        "median_ms": medians,
        "p95_ms": p95,
    }

PERSONA = (CFG.get("llm") or {}).get("persona") or CFG.get("persona") or ""
CHAT_HISTORY: list[dict[str, str]] = []
_HISTORY_CFG = (CFG.get("llm") or {}).get("history") or {}
if not isinstance(_HISTORY_CFG, dict):
    _HISTORY_CFG = {}


def _history_int(name: str, default: int, minimum: int = 1) -> int:
    try:
        value = int(_HISTORY_CFG.get(name, default))
    except (TypeError, ValueError):
        value = default
    return max(minimum, value)


# store_turns limits the in-memory recording; recent_turns is the maximum
# number of complete question/answer pairs sent to the LLM.  The latter was
# accidentally the same 12-entry window used for storage, leaving only six
# effective exchanges in the prompt.
HISTORY_STORE_TURNS = _history_int("store_turns", 300)
HISTORY_RECENT_TURNS = _history_int("recent_turns", 300)
HISTORY_MAX_TOKENS = _history_int("max_context_tokens", 64000, minimum=1000)


STT_NODE = CFG.get("stt") or {}
STT_NAME = str(STT_NODE.get("profile") or "whisper")
STT = dict((STT_NODE.get("profiles") or {}).get(STT_NAME) or STT_NODE)
STT_BACKEND = str(STT.get("backend") or "whispercpp").lower()
STT_LOCAL_NAME = str(STT_NODE.get("fallback_profile") or "whisper")
STT_LOCAL = dict((STT_NODE.get("profiles") or {}).get(STT_LOCAL_NAME) or STT)
STT_VAD = bool(STT_NODE.get("vad", False))
STT_VAD_MODEL = str(resolve_path(STT_NODE.get("vad_model") or
                                "../models/whisper/ggml-silero-v6.2.0.bin"))
STT_GUARD = bool(STT_NODE.get("guard", False))


def _whisper_model_path(profile: dict, override: str | None = None) -> str:
    models = profile.get("whisper_models") or {}
    choice = override if override else profile.get("whisper_model")
    if isinstance(models, dict) and choice in models:
        choice = models[choice]
    return str(resolve_path(choice or "../models/whisper/ggml-small-q5_1.bin"))


WHISPER_SERVER_EXE = str(resolve_path(
    STT_LOCAL.get("whisper_server_exe") or
    "../server/whisper/whisper-server.exe"))
WHISPER_SERVER_PORT = int(STT_NODE.get("whisper_server_port") or 8796)
WHISPER_SERVER_URL = f"http://127.0.0.1:{WHISPER_SERVER_PORT}"
STT_PREWARM = bool(STT_NODE.get("prewarm", False))
STT_WHISPER_GPU = bool(STT_NODE.get("whisper_use_gpu", False))
STT_WHISPER_THREADS = int(STT_NODE.get("whisper_threads") or min(8, os.cpu_count() or 4))
WHISPER_MODEL = _whisper_model_path(STT_LOCAL, STT_NODE.get("whisper_model"))
WHISPER_FALLBACK_MODEL = _whisper_model_path(
    STT_LOCAL,
    STT_NODE.get("whisper_fallback_model") or STT_LOCAL.get("whisper_fallback_model")
    or "large-v3-turbo-q5_0",
)
WHISPER_ACTIVE_MODEL = WHISPER_MODEL
STT_LOCAL_MODEL_NAME = Path(WHISPER_MODEL).stem


def _whisper_model_candidates() -> list[str]:
    """Main model first, then the quantized fallback if it exists."""
    found: list[str] = []
    for candidate in (WHISPER_MODEL, WHISPER_FALLBACK_MODEL):
        if candidate and candidate not in found and Path(candidate).is_file():
            found.append(candidate)
    return found
STT_LANGUAGE = str(STT.get("language") or CFG["stt"].get("language") or "de")
STT_LOCAL_LANGUAGE = str(STT_LOCAL.get("language") or STT_LANGUAGE or "de")
_STT_GROQ_SKIP_UNTIL = 0.0
_STT_GROQ_COOLDOWN_S = 300.0


def _active_stt_name() -> str:
    """Configured STT profile, or local fallback while Groq is cooling down."""
    if (STT_BACKEND == "groq" and _STT_GROQ_SKIP_UNTIL
            and time.time() < _STT_GROQ_SKIP_UNTIL):
        return STT_LOCAL_NAME
    return STT_NAME


_WHISPER_SERVER_PROC: asyncio.subprocess.Process | None = None
_WHISPER_SERVER_READY = False
_WHISPER_SERVER_ERROR = ""
_WHISPER_SERVER_LOCK = asyncio.Lock()
_WHISPER_SERVER_LOG = ROOT / "logs" / "whisper-server.log"


async def _whisper_server_healthy() -> bool:
    try:
        r = await http_client().get(f"{WHISPER_SERVER_URL}/health", timeout=1.5)
        return r.status_code == 200 and (r.json() or {}).get("status") == "ok"
    except Exception:
        return False


def _whisper_server_tail() -> str:
    try:
        return _WHISPER_SERVER_LOG.read_bytes()[-1200:].decode(
            "utf-8", errors="replace").strip()
    except Exception:
        return ""


async def _wait_whisper_server(proc: asyncio.subprocess.Process | None,
                               timeout: float = 180.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if await _whisper_server_healthy():
            return True
        if proc is not None and proc.returncode is not None:
            return False
        await asyncio.sleep(0.5)
    return False


async def ensure_whisper_server() -> None:
    """Start the persistent whisper.cpp server once; reuse it for every STT."""
    global _WHISPER_SERVER_PROC, _WHISPER_SERVER_READY, _WHISPER_SERVER_ERROR, WHISPER_ACTIVE_MODEL
    if await _whisper_server_healthy():
        _WHISPER_SERVER_READY = True
        _WHISPER_SERVER_ERROR = ""
        return
    async with _WHISPER_SERVER_LOCK:
        if await _whisper_server_healthy():
            _WHISPER_SERVER_READY = True
            _WHISPER_SERVER_ERROR = ""
            return
        proc = _WHISPER_SERVER_PROC
        if proc is not None and proc.returncode is None:
            if await _wait_whisper_server(proc, 5):
                _WHISPER_SERVER_READY = True
                _WHISPER_SERVER_ERROR = ""
                return
            proc.terminate()
            try:
                await asyncio.wait_for(proc.wait(), 5)
            except Exception:
                proc.kill()
            _WHISPER_SERVER_PROC = None
            proc = None
        if not Path(WHISPER_SERVER_EXE).exists():
            _WHISPER_SERVER_ERROR = f"whisper-server missing: {WHISPER_SERVER_EXE}"
            raise RuntimeError(_WHISPER_SERVER_ERROR)
        candidates = _whisper_model_candidates()
        if not candidates:
            _WHISPER_SERVER_ERROR = (
                f"Whisper model missing: {WHISPER_MODEL} (fallback {WHISPER_FALLBACK_MODEL})"
            )
            raise RuntimeError(_WHISPER_SERVER_ERROR)
        if STT_VAD and not Path(STT_VAD_MODEL).exists():
            _WHISPER_SERVER_ERROR = f"VAD model missing: {STT_VAD_MODEL}"
            raise RuntimeError(_WHISPER_SERVER_ERROR)
        _WHISPER_SERVER_LOG.parent.mkdir(exist_ok=True)
        last_error = ""
        for model_path in candidates:
            args = [WHISPER_SERVER_EXE, "--host", "127.0.0.1",
                    "--port", str(WHISPER_SERVER_PORT),
                    "--model", model_path,
                    "--language", STT_LOCAL_LANGUAGE,
                    "--inference-path", "/inference"]
            if STT_VAD:
                args += ["--vad", "-vm", STT_VAD_MODEL]
            if not STT_WHISPER_GPU:
                args += ["--no-gpu", "--threads", str(STT_WHISPER_THREADS)]
            log = open(_WHISPER_SERVER_LOG, "ab")
            try:
                proc = await asyncio.create_subprocess_exec(
                    *args, cwd=str(Path(WHISPER_SERVER_EXE).parent),
                    stdin=asyncio.subprocess.DEVNULL, stdout=log, stderr=log,
                    creationflags=CREATE_NO_WINDOW)
            finally:
                log.close()
            _WHISPER_SERVER_PROC = proc
            _WHISPER_SERVER_READY = False
            if await _wait_whisper_server(proc, 180):
                WHISPER_ACTIVE_MODEL = model_path
                _WHISPER_SERVER_READY = True
                _WHISPER_SERVER_ERROR = ""
                return
            tail = _whisper_server_tail()
            try:
                proc.kill()
            except Exception:
                pass
            _WHISPER_SERVER_PROC = None
            last_error = (
                f"whisper-server not ready with {Path(model_path).name}: {tail[-500:]}"
            )
            print(f"[whisper-server] {Path(model_path).name} failed, trying next model", flush=True)
        _WHISPER_SERVER_ERROR = last_error or "whisper-server not ready"
        raise RuntimeError(_WHISPER_SERVER_ERROR)


async def _prewarm_whisper_server() -> None:
    global _WHISPER_SERVER_ERROR
    try:
        await ensure_whisper_server()
        print(f"[whisper-server] ready at {WHISPER_SERVER_URL}", flush=True)
    except Exception as exc:  # noqa: BLE001
        _WHISPER_SERVER_ERROR = str(exc)
        print(f"[whisper-server] Prewarm failed: {exc}", flush=True)


async def stt_groq(data: bytes, mime: str, filename: str) -> str:
    if not GROQ_KEY:
        raise RuntimeError("GROQ_API_KEY missing in secrets file")
    headers = {"Authorization": f"Bearer {GROQ_KEY}", "User-Agent": "Mozilla/5.0"}
    files = {"file": (filename, data, mime or "audio/webm")}
    form = {
        "model": STT.get("model") or "whisper-large-v3-turbo",
        "language": STT_LANGUAGE,
        "response_format": "verbose_json",
        "temperature": "0",
    }
    resp = await http_client().post(
        "https://api.groq.com/openai/v1/audio/transcriptions",
        headers=headers, files=files, data=form, timeout=20,
    )
    resp.raise_for_status()
    return _transcript_from_payload(resp.json())


async def stt_local(data: bytes, mime: str, filename: str) -> str:
    """Local Whisper via the persistent whisper-server (ffmpeg -> WAV)."""
    import tempfile

    global _WHISPER_SERVER_READY
    ext = Path(filename or "audio.webm").suffix or ".webm"

    def to_wav() -> bytes:
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / f"src{ext}"
            wav = Path(td) / "in.wav"
            src.write_bytes(data)
            subprocess.run([FFMPEG, "-v", "error", "-y", "-i", str(src),
                            "-ar", "16000", "-ac", "1", str(wav)],
                           check=True, capture_output=True, timeout=120,
                           creationflags=CREATE_NO_WINDOW)
            return wav.read_bytes()

    wav = await asyncio.to_thread(to_wav)
    await ensure_whisper_server()
    try:
        resp = await http_client().post(
            f"{WHISPER_SERVER_URL}/inference",
            files={"file": ("in.wav", wav, "audio/wav")},
            data={"language": STT_LOCAL_LANGUAGE, "response_format": "verbose_json"},
            timeout=180,
        )
        resp.raise_for_status()
        return _transcript_from_payload(resp.json())
    except Exception:
        _WHISPER_SERVER_READY = False
        raise


async def stt_from_bytes(data: bytes, mime: str, filename: str) -> str:
    global _STT_GROQ_SKIP_UNTIL
    metrics = _wav_voice_metrics(data)
    if metrics is not None:
        STATS["last_stt_audio"] = metrics
    if _wav_metrics_has_speech(metrics) is False:
        STATS["stt_skipped_silence"] = int(STATS.get("stt_skipped_silence") or 0) + 1
        return ""
    if STT_BACKEND == "groq":
        local_ready = Path(WHISPER_SERVER_EXE).exists() and bool(_whisper_model_candidates())
        if local_ready and time.time() < _STT_GROQ_SKIP_UNTIL:
            try:
                return _stt_accept(await stt_local(data, mime, filename), data, metrics)
            except Exception as exc:  # noqa: BLE001
                STATS["last_error"] = f"stt local (Groq cooldown): {exc}"
        try:
            return _stt_accept(await stt_groq(data, mime, filename), data, metrics)
        except Exception as exc:  # noqa: BLE001
            # Groq rate limit / quota / network: fall back to local whisper.cpp
            STATS["last_error"] = f"stt groq: {exc}"
            if getattr(getattr(exc, "response", None), "status_code", None) == 429:
                # Whisper prewarm is off by default to save VRAM. The first
                # Groq 429 is the signal to start loading it immediately.
                if not _WHISPER_SERVER_READY:
                    asyncio.create_task(_prewarm_whisper_server())
            if local_ready:
                _STT_GROQ_SKIP_UNTIL = time.time() + _STT_GROQ_COOLDOWN_S
                try:
                    return _stt_accept(await stt_local(data, mime, filename), data, metrics)
                except Exception as exc2:  # noqa: BLE001
                    STATS["last_error"] = f"stt groq: {exc}; stt local: {exc2}"
                    raise
            raise
    try:
        return _stt_accept(await stt_local(data, mime, filename), data, metrics)
    except Exception as exc:  # noqa: BLE001
        STATS["last_error"] = f"stt local: {exc}"
        if GROQ_KEY:
            return _stt_accept(await stt_groq(data, mime, filename), data, metrics)
        raise


_STT_MARKER_RE = re.compile(r"\[[^\]]+\]|<[^>]+>")


def _transcript_from_payload(payload: dict) -> str:
    """Use Whisper's segment confidence to drop non-speech hallucinations.

    Plain ``json`` omits no_speech_prob/avg_logprob entirely, so "Vielen Dank."
    from laughter or a cough looked like a confident transcript.  verbose_json
    carries those signals; if it has no segments (older server), fall back to
    the plain text exactly as before.
    """
    text = str(payload.get("text") or "").strip()
    segments = payload.get("segments")
    if not isinstance(segments, list) or not segments:
        return text
    kept: list[str] = []
    for seg in segments:
        if not isinstance(seg, dict):
            continue
        piece = str(seg.get("text") or "").strip()
        if not piece:
            continue
        try:
            no_speech = float(seg.get("no_speech_prob") or 0.0)
            logprob = float(seg.get("avg_logprob") or 0.0)
        except (TypeError, ValueError):
            no_speech, logprob = 0.0, 0.0
        if no_speech >= 0.50 or logprob < -0.8:
            continue
        kept.append(piece)
    return re.sub(r"\s+", " ", " ".join(kept)).strip()


def _wav_bytes_from_pcm16(pcm: bytes, rate: int) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(int(rate or 16000))
        wav.writeframes(pcm)
    return out.getvalue()


def _wav_voice_metrics(data: bytes) -> dict | None:
    """Measure raw and 50-ms-frame speech evidence in a PCM16 WAV."""
    try:
        if not data.startswith(b"RIFF") or data[8:12] != b"WAVE":
            return None
        with wave.open(io.BytesIO(data), "rb") as wav:
            if wav.getsampwidth() != 2:
                return None
            rate = wav.getframerate()
            channels = wav.getnchannels()
            frames = wav.readframes(wav.getnframes())
        duration = len(frames) / (2 * max(1, channels) * max(1, rate))
        if len(frames) < 4:
            return None
        frame_bytes = max(2, int(rate * 0.05) * 2 * max(1, channels))
        voiced_ms = 0
        for offset in range(0, len(frames) - frame_bytes + 1, frame_bytes):
            if audioop.rms(frames[offset:offset + frame_bytes], 2) >= 400:
                voiced_ms += 50
        return {"duration": round(duration, 3), "raw_rms": audioop.rms(frames, 2),
                "peak": audioop.max(frames, 2), "voiced_ms": voiced_ms}
    except Exception:  # noqa: BLE001
        return None


def _wav_metrics_has_speech(metrics: dict | None) -> bool | None:
    if metrics is None:
        return None
    return (metrics["duration"] >= 0.20 and metrics["raw_rms"] >= 250
            and metrics["peak"] >= 900 and metrics["voiced_ms"] >= 100)


def _wav_has_speech(data: bytes) -> bool | None:
    """Return False for silent/too-short PCM16 WAV, None if not inspectable."""
    return _wav_metrics_has_speech(_wav_voice_metrics(data))


def _stt_guard(text: str) -> str:
    """Keep bracket markers, drop hallucinated prose next to them.

    The guard works independently of the optional VAD. It is deliberately
    conservative: a transcript containing marker tokens plus ordinary words is
    reduced to the markers (for example "[MUSIK] Hallo" -> "[MUSIK]").
    """
    if not text:
        return text
    markers = _STT_MARKER_RE.findall(text)
    rest = _STT_MARKER_RE.sub(" ", text)
    has_words = bool(re.search(r"[0-9A-Za-zÄÖÜäöüß]", rest))
    # A transcript that consists only of markers such as "[MUSIK]" is not
    # speech, even when the optional marker guard is disabled.
    if markers and not has_words:
        return ""
    if not STT_GUARD or not markers:
        return text
    return " ".join(markers)


_STT_SILENCE_PHRASES = frozenset({
    "vielen dank", "vielen dank für ihre aufmerksamkeit", "vielen dank fürs zuschauen",
    "vielen dank fürs zuhören", "danke", "danke schön", "danke sehr",
    "bis zum nächsten mal", "bis bald", "auf wiedersehen", "tschüss",
    "hohoho", "ho ho ho", "frohe weihnachten", "merry christmas",
    "untertitel der amara org community", "untertitel im auftrag des zdf",
    "copyright wdr 2020",
})


def _stt_accept(text: str, audio: bytes, metrics: dict | None = None) -> str:
    """Reject low-evidence known Whisper silence hallucinations."""
    text = _stt_guard(text)
    if not text:
        return text
    normalized = re.sub(r"[^a-zäöüß0-9]+", " ", text.lower()).strip()
    if normalized in _STT_SILENCE_PHRASES:
        metrics = metrics if metrics is not None else (_wav_voice_metrics(audio) or {})
        if int(metrics.get("voiced_ms") or 0) < 400:
            STATS["stt_skipped_hallucination"] = int(STATS.get("stt_skipped_hallucination") or 0) + 1
            return ""
    return text


def _estimate_tokens(text: str) -> int:
    """Conservative local approximation; no tokenizer service is required."""
    return max(1, (len(text) + 2) // 3)


def _history_context(max_tokens: int | None = None) -> list[dict[str, str]]:
    """Return the newest complete question/answer pairs within both limits.

    ``store_turns`` only bounds CHAT_HISTORY retention.  The prompt window is
    independently capped by ``recent_turns`` and a conservative character
    budget so long answers cannot grow the request without bound.
    """
    if max_tokens is None:
        max_tokens = HISTORY_MAX_TOKENS
    pairs: list[list[dict[str, str]]] = []
    used = 0
    for i in range(len(CHAT_HISTORY) - 2, -1, -2):
        pair = CHAT_HISTORY[i:i + 2]
        if len(pair) != 2 or pair[0].get("role") != "user" or pair[1].get("role") != "assistant":
            break
        cost = sum(_estimate_tokens(str(m.get("content") or "")) + 4 for m in pair)
        if pairs and used + cost > max_tokens:
            break
        if len(pairs) >= HISTORY_RECENT_TURNS:
            break
        pairs.append(pair)
        used += cost
    selected: list[dict[str, str]] = []
    for pair in reversed(pairs):
        selected.extend(pair)
    return selected


def llm_messages(user_text: str, extra_persona: str = "",
                 image: str | None = None) -> list[dict]:
    from datetime import datetime

    weekdays = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
    now = datetime.now()
    stamp = f"{weekdays[now.weekday()]}, {now.day}.{now.month}.{now.year}, {now.hour}:{now.minute:02d} Uhr"
    system = PERSONA
    if image:
        system += ("\n\nWenn ein Bild beiliegt, beschreibe nur, was tatsächlich zu sehen ist, "
                   "und erfinde nichts. Nutze das Bild nur, wenn die Frage sich darauf bezieht; "
                   "beschreibe es nicht ungefragt. Antworte weiterhin kurz in gesprochener Sprache.")
    if extra_persona:
        system += "\n\n" + extra_persona
    timed_user_text = f"{user_text}\n\nAktuelles Datum und Uhrzeit: {stamp}."
    reserve = _estimate_tokens(system) + _estimate_tokens(timed_user_text) + int(
        (CFG.get("llm") or {}).get("max_tokens") or 240
    ) + 64
    history_budget = max(0, HISTORY_MAX_TOKENS - reserve)
    msgs = [{"role": "system", "content": system}]
    msgs.extend(_history_context(history_budget))
    if image:
        msgs.append({"role": "user", "content": [
            {"type": "text", "text": timed_user_text},
            {"type": "image_url", "image_url": {"url": image}},
        ]})
    else:
        msgs.append({"role": "user", "content": timed_user_text})
    return msgs


async def llm_stream(user_text: str, extra_persona: str = "",
                     image: str | None = None,
                     meta: dict | None = None) -> AsyncIterator[str]:
    if not LLM_KEY:
        raise RuntimeError(f"{CFG['llm']['key_env']} missing in secrets file")
    payload = {
        "model": CFG["llm"]["model"],
        "messages": llm_messages(user_text, extra_persona, image),
        "stream": True,
        "temperature": CFG["llm"].get("temperature", 0.7),
        "max_tokens": CFG["llm"].get("max_tokens", 240),
    }
    payload.update(CFG["llm"].get("extra_body") or {})
    headers = {"Authorization": f"Bearer {LLM_KEY}", "Content-Type": "application/json"}
    async with http_client().stream("POST", CFG["llm"]["base_url"].rstrip("/") + "/chat/completions",
                                     json=payload, headers=headers, timeout=90) as resp:
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                if not line or not line.startswith("data:"):
                    continue
                chunk = line[5:].strip()
                if chunk == "[DONE]":
                    return
                try:
                    obj = json.loads(chunk)
                except json.JSONDecodeError:
                    continue
                choice = (obj.get("choices") or [{}])[0]
                finish = choice.get("finish_reason")
                if finish and meta is not None:
                    meta["finish_reason"] = finish
                delta = choice.get("delta") or {}
                piece = delta.get("content") or ""
                if piece:
                    yield piece


async def _piper_reader(proc) -> None:
    global _PIPER_PROC, _PIPER_READY
    try:
        while True:
            raw = await proc.stdout.readline()
            if not raw:
                break
            try:
                msg = json.loads(raw.decode("utf-8", "replace"))
            except json.JSONDecodeError:
                continue
            if msg.get("ready"):
                _PIPER_READY = True
                continue
            waiter = _PIPER_WAITERS.get(msg.get("id"))
            if waiter is None:
                continue
            await waiter.put(msg)
            if msg.get("error") or msg.get("done"):
                _PIPER_WAITERS.pop(msg.get("id"), None)
    except asyncio.CancelledError:
        pass
    except Exception as exc:  # noqa: BLE001
        STATS["last_error"] = f"piper reader: {exc}"
    finally:
        if _PIPER_PROC is proc:
            _PIPER_PROC = None
            _PIPER_READY = False
        for waiter in list(_PIPER_WAITERS.values()):
            await waiter.put({"error": "Piper Worker beendet"})
        _PIPER_WAITERS.clear()


async def ensure_piper_worker():
    global _PIPER_PROC, _PIPER_READER, _PIPER_READY
    async with _PIPER_START_LOCK:
        if _PIPER_PROC is not None and _PIPER_PROC.returncode is None:
            return _PIPER_PROC
        env = os.environ.copy()
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        if PIPER_CUDA.is_dir():
            env["PATH"] = str(PIPER_CUDA) + os.pathsep + env.get("PATH", "")
        args = [str(ROOT / "venv" / "Scripts" / "python.exe"), "-u",
                str(ROOT / "server" / "piper_worker.py"), "--model", str(voice_path())]
        speaker = PIPER.get("speaker")
        if speaker is not None and int(speaker) >= 0:
            args += ["--speaker", str(int(speaker))]
        log_path = ROOT / "logs" / "piper_worker.out"
        log_path.parent.mkdir(exist_ok=True)
        with open(log_path, "ab") as log:
            proc = await asyncio.create_subprocess_exec(
                *args, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                stderr=log, creationflags=CREATE_NO_WINDOW, env=env,
                limit=32 * 1024 * 1024)
        _PIPER_PROC = proc
        _PIPER_READY = False
        _PIPER_READER = asyncio.create_task(_piper_reader(proc))
        return proc


async def _prewarm_piper() -> None:
    try:
        await ensure_piper_worker()
    except Exception as exc:  # noqa: BLE001
        STATS["last_error"] = f"piper prewarm: {exc}"


async def tts_stream(text: str) -> AsyncIterator[bytes]:
    global _PIPER_NEXT_ID
    text = normalize_tts_text(text)
    if not text:
        return
    proc = await ensure_piper_worker()
    waiter: asyncio.Queue = asyncio.Queue()
    async with _PIPER_SEND_LOCK:
        _PIPER_NEXT_ID += 1
        req_id = _PIPER_NEXT_ID
        _PIPER_WAITERS[req_id] = waiter
        try:
            proc.stdin.write((json.dumps({"id": req_id, "text": text},
                                         ensure_ascii=False) + "\n").encode("utf-8"))
            await proc.stdin.drain()
        except Exception as exc:  # noqa: BLE001
            _PIPER_WAITERS.pop(req_id, None)
            raise RuntimeError(f"Piper Worker nicht erreichbar: {exc}") from exc
    done = False
    got_audio = 0
    try:
        while True:
            msg = await waiter.get()
            if msg.get("error"):
                raise RuntimeError(str(msg["error"]))
            if msg.get("audio_b64"):
                chunk = base64.b64decode(msg["audio_b64"])
                if chunk:
                    got_audio += len(chunk)
                    yield chunk
            if msg.get("done"):
                done = True
                break
        if not got_audio:
            raise RuntimeError("Piper lieferte keinen Ton")
    finally:
        _PIPER_WAITERS.pop(req_id, None)
        if not done:
            async with _PIPER_SEND_LOCK:
                try:
                    if proc.stdin and proc.returncode is None:
                        proc.stdin.write((json.dumps({"type": "cancel", "id": req_id}) + "\n").encode())
                        await proc.stdin.drain()
                except Exception:  # noqa: BLE001
                    pass


async def speak(text: str, sink) -> None:
    async for pcm in tts_stream(text):
        await sink(pcm)


FFMPEG = ffmpeg_path()
SPEED = float((CFG.get("tts") or {}).get("speed", 1.2))
# one utterance for the whole answer: no cuts at commas or after the first words,
# so there are no artificial pauses between fragments. Costs a later first tone.
WHOLE = bool((CFG.get("tts") or {}).get("whole", True))
# streaming mode: collect complete sentences until this many characters before
# handing a passage to Piper (0 = old behaviour with its very short first chunks)
GROUP_CHARS = int((CFG.get("tts") or {}).get("group_chars", 0) or 0)


async def stretch_audio(pcm: bytes, speed: float = None) -> bytes:
    """Play the sentence faster without changing its pitch (ffmpeg atempo).

    Piper's own --length_scale saturates (0.5 only gives ~28 % shorter audio), so the
    tempo is applied to the finished PCM instead. Audio and lip-sync frames then use
    the same signal, so the mouth stays in sync.
    """
    speed = SPEED if speed is None else speed
    if speed <= 1.01 or not pcm or not Path(FFMPEG).exists():
        return pcm
    try:
        proc = await asyncio.create_subprocess_exec(
            FFMPEG, "-v", "error", "-f", "s16le", "-ar", str(RATE), "-ac", "1",
            "-i", "pipe:0", "-filter:a", f"atempo={speed:.3f}", "-f", "s16le", "pipe:1",
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW)
        out, _ = await proc.communicate(pcm)
        return out if out and len(out) > 1000 else pcm
    except Exception:
        return pcm


LIPSYNC_URL = (CFG.get("lipsync") or {}).get("url", "http://127.0.0.1:8790")
if not LIPSYNC_URL.startswith("http"):
    LIPSYNC_URL = "http://" + LIPSYNC_URL
LIPSYNC_ON = bool((CFG.get("lipsync") or {}).get("enabled", True))


def progress_modes() -> dict[str, str]:
    """UI progress style: video and the live Wav2Lip turn (dots, percent or none)."""
    node = CFG.get("progress") or {}
    if not isinstance(node, dict):
        node = {}

    def valid(value: object) -> str:
        text = str(value or "dots").lower()
        return text if text in ("dots", "percent", "none") else "dots"

    return {"video": valid(node.get("video", "dots")),
            "wav2lip": valid(node.get("wav2lip", "dots"))}


async def lipsync(pcm: bytes, progress_cb=None,
                  frame_start: int = 0, frame_count: int | None = None) -> dict | None:
    """Ask the GPU worker for lip-synced mouth frames for one sentence."""
    if not LIPSYNC_ON or not pcm:
        return None
    progress_id = uuid.uuid4().hex[:12]
    poll_task: asyncio.Task | None = None

    async def poll_progress() -> None:
        last = -1
        while True:
            try:
                pr = await http_client().get(f"{LIPSYNC_URL}/progress",
                                             params={"id": progress_id}, timeout=2)
                if pr.status_code == 200:
                    value = max(0, min(100, int(pr.json().get("progress", 0))))
                    if value != last:
                        last = value
                        await progress_cb(value)
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                pass
            await asyncio.sleep(0.15)

    try:
        # long answers take longer than the old 30 s: at ~120 ms/frame a 10 s
        # utterance needs about 30 s, and on timeout the browser fell back to the
        # mouth photos. Keep the request alive instead.
        if progress_cb is not None:
            poll_task = asyncio.create_task(poll_progress())
        payload = {"pcm_b64": base64.b64encode(pcm).decode("ascii"),
                   "rate": RATE, "progress_id": progress_id}
        if frame_count is not None:
            payload["frame_start"] = max(0, int(frame_start))
            payload["frame_count"] = max(1, int(frame_count))
        r = await http_client().post(f"{LIPSYNC_URL}/sync",
                                     json=payload,
                                     timeout=300)
        if r.status_code != 200:
            return None
        data = r.json()
        if not data.get("frames") and not data.get("openness"):
            return None
        return data
    except Exception as exc:  # noqa: BLE001
        STATS["lipsync_error"] = str(exc)[:120]
        return None
    finally:
        if poll_task is not None:
            poll_task.cancel()
            try:
                await poll_task
            except BaseException:  # noqa: BLE001
                pass


def _remember_turn(user_text: str, assistant: str) -> None:
    CHAT_HISTORY.append({"role": "user", "content": user_text})
    CHAT_HISTORY.append({"role": "assistant", "content": assistant})
    del CHAT_HISTORY[:-HISTORY_STORE_TURNS * 2]


async def run_turn(user_text: str, send_json, send_pcm, extra_persona: str = "",
                   progress_cb=None, image: str | None = None,
                   tts: bool = True, lip_sync: bool = True) -> str:
    """LLM -> one or more TTS utterances (each with lip sync) -> one segment each."""
    t0 = time.perf_counter()
    STATS.pop("first_segment_sent", None)
    for key in TURN_TIMING_KEYS:
        STATS.pop(key, None)
    timings: dict[str, int] = {}

    def elapsed_ms() -> int:
        return int((time.perf_counter() - t0) * 1000)

    if not tts:
        # Video mode only needs the text; the video worker runs Piper itself
        # once for the whole answer. Saving the turn is still required.
        meta_text: dict = {}
        pieces: list[str] = []
        async for piece in llm_stream(user_text, extra_persona, image, meta=meta_text):
            pieces.append(piece)
        reply = "".join(pieces).strip()
        if meta_text.get("finish_reason") == "length":
            reply = complete_sentence_prefix(reply)
        if reply:
            _remember_turn(user_text, reply)
            STATS["turns"] += 1
        return reply

    buffer = ""
    reply_parts: list[str] = []
    spoken_texts: list[str] = []
    tts_queue: asyncio.Queue[str | None] = asyncio.Queue()
    segment_seq = 0

    async def tts_worker() -> None:
        nonlocal segment_seq
        while True:
            sentence = await tts_queue.get()
            if sentence is None:
                return
            if not normalize_tts_text(sentence):
                continue
            pcm = bytearray()
            t_tts = time.perf_counter()
            async for chunk in tts_stream(sentence):
                if chunk and "tts_first_chunk_ms" not in timings:
                    timings["tts_first_chunk_ms"] = elapsed_ms()
                pcm.extend(chunk)
            timings["tts_ms"] = timings.get("tts_ms", 0) + int(
                (time.perf_counter() - t_tts) * 1000)
            if not pcm:
                raise RuntimeError("Piper lieferte keinen Ton")
            # faster playback, same pitch - the mouth is rendered from this signal
            pcm = bytearray(await stretch_audio(bytes(pcm)))
            frame_count = 24
            total_frames = 0
            frames = await lipsync(bytes(pcm), progress_cb=progress_cb,
                                   frame_start=0, frame_count=frame_count) if lip_sync else None
            if frames:
                total_frames = int(frames.get("total_frames") or len(frames.get("frames") or []))
            if frames and "first_frame_ms" not in timings:
                timings["first_frame_ms"] = elapsed_ms()
            segment_seq += 1
            seg_id = segment_seq
            segment = {
                "type": "segment",
                "id": seg_id,
                "text": sentence,
                "audio_b64": base64.b64encode(bytes(pcm)).decode("ascii"),
                "rate": RATE,
            }
            if frames:
                segment.update({
                    "fps": frames.get("fps", 25),
                    "box": frames.get("box"),
                    "patch": frames.get("patch"),
                    "size": frames.get("size", 96),
                    "frames": frames.get("frames"),
                    "openness": frames.get("openness"),
                })
                STATS["lipsync_frames"] = len(frames.get("frames") or [])
            if "first_audio_segment_ms" not in timings:
                timings["first_audio_segment_ms"] = elapsed_ms()
            await send_json(segment)
            spoken_texts.append(sentence)
            sent_frames = len(frames.get("frames") or []) if frames else 0
            while lip_sync and frames and sent_frames < total_frames:
                more = await lipsync(bytes(pcm), progress_cb=progress_cb,
                                     frame_start=sent_frames, frame_count=frame_count)
                if not more or not more.get("frames"):
                    break
                new_frames = more.get("frames") or []
                if not new_frames:
                    break
                await send_json({"type": "frames_more", "id": seg_id,
                                 "frames": new_frames, "openness": more.get("openness")})
                sent_frames += len(new_frames)
                if frames.get("fps"):
                    STATS["lipsync_frames"] = sent_frames

    worker = asyncio.create_task(tts_worker())
    pending = ""
    meta: dict = {}
    try:
        async for piece in llm_stream(user_text, extra_persona, image, meta=meta):
            if piece and "llm_first_token_ms" not in timings:
                timings["llm_first_token_ms"] = elapsed_ms()
            buffer += piece
            reply_parts.append(piece)
            await send_json({"type": "reply_delta", "text": piece})
            if WHOLE:
                continue          # one utterance for the whole answer
            if GROUP_CHARS > 0:
                # longer Piper passages: only complete sentences, collected
                # until GROUP_CHARS is reached (no cuts at commas or mid-word)
                parts = split_sentences(buffer)
                while len(parts) > 1:
                    sentence = parts.pop(0).strip()
                    buffer = " ".join(parts)
                    if sentence:
                        if not STATS.get("first_segment_sent"):
                            await tts_queue.put(sentence)
                            STATS["first_segment_sent"] = True
                            pending = ""
                        else:
                            pending = (pending + " " + sentence).strip()
                            if len(pending) >= GROUP_CHARS:
                                await tts_queue.put(pending)
                                pending = ""
                    parts = split_sentences(buffer)
                if not STATS.get("first_segment_sent") and len(buffer) > 18:
                    # First block: use a short clause or first-word boundary
                    # immediately instead of waiting for GROUP_CHARS.
                    space = buffer.rfind(" ", 12, 30)
                    cut = space if space > 12 else -1
                    if cut < 0:
                        m = re.search(r"[,;:]\s+", buffer[12:])
                        if m:
                            cut = 12 + m.start() + 1
                    if cut > 12:
                        sentence = buffer[:cut].strip()
                        buffer = buffer[cut:].strip()
                        await tts_queue.put(sentence)
                        STATS["first_segment_sent"] = True
                        continue
                if len(buffer) > GROUP_CHARS * 2 + 100:
                    # no sentence boundary for a long time: cut at a word boundary
                    cut = buffer.rfind(" ", GROUP_CHARS, GROUP_CHARS + 100)
                    if cut > 0:
                        pending = (pending + " " + buffer[:cut].strip()).strip()
                        buffer = buffer[cut:].strip()
                        await tts_queue.put(pending)
                        pending = ""
                continue
            parts = split_sentences(buffer)
            while len(parts) > 1:
                sentence = parts.pop(0).strip()
                buffer = " ".join(parts)
                if len(sentence) > 1:
                    await tts_queue.put(sentence)
                parts = split_sentences(buffer)
            # the very first segment is cut short at a word boundary, whatever
            # the punctuation: the lip sync worker needs ~43 ms per frame, so a
            # short opening chunk is what decides how fast she starts talking
            if not STATS.get("first_segment_sent") and len(buffer) > 18:
                space = buffer.rfind(" ", 12, 30)
                if space > 12:
                    await tts_queue.put(buffer[:space].strip())
                    buffer = buffer[space:].strip()
                    STATS["first_segment_sent"] = True
                    continue
            if len(buffer) > 45:
                m = re.search(r"[,;:]\s+", buffer[12:])
                if m:
                    cut = 12 + m.start() + 1
                    await tts_queue.put(buffer[:cut].strip())
                    buffer = buffer[cut:].strip()
                    STATS["first_segment_sent"] = True
        timings["llm_ms"] = elapsed_ms()
        truncated = meta.get("finish_reason") == "length"
        reply = "".join(reply_parts).strip()
        if truncated:
            reply = complete_sentence_prefix(reply)
        if WHOLE:
            tail = reply if truncated else buffer.strip()
        elif GROUP_CHARS > 0:
            tail = (pending + " " + (complete_sentence_prefix(buffer) if truncated
                                     else buffer)).strip()
        else:
            tail = complete_sentence_prefix(buffer) if truncated else buffer.strip()
        if tail:
            await tts_queue.put(tail)
        await tts_queue.put(None)
        await worker
    except asyncio.CancelledError:
        if user_text:
            partial = " ".join(spoken_texts).strip()
            if partial:
                _remember_turn(user_text, partial + " [unterbrochen]")
            else:
                _remember_turn(user_text, "[unterbrochen – noch keine Antwort gesprochen]")
        worker.cancel()
        raise
    finally:
        if not worker.done():
            worker.cancel()
        try:
            await worker
        except BaseException:
            pass

    STATS.update(timings)
    if timings:
        TURN_LATENCY_SAMPLES.append(dict(timings))
        print("[timing] " + " ".join(f"{k}={v}" for k, v in timings.items()), flush=True)
    if reply:
        _remember_turn(user_text, reply)
        STATS["turns"] += 1
    return reply


@app.get("/")
async def index(request: Request):
    # microphones only work in a secure context: send plain-HTTP visitors to TLS.
    # 127.0.0.1/localhost are exempt (local tests, and Chrome allows mic there).
    tls = (CFG.get("server") or {}).get("tls") or CFG.get("tls") or {}
    host = (request.headers.get("host") or "").split(":")[0]
    if tls.get("enabled") and request.url.scheme == "http" and host not in ("127.0.0.1", "localhost"):
        q = f"?{request.url.query}" if request.url.query else ""
        return RedirectResponse(f"https://{host}:{tls['port']}/{q}", status_code=308)
    return FileResponse(str(ROOT / "web" / "index.html"))


SETUP_HTML = """<!DOCTYPE html><html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__AVATAR_NAME__ - Zertifikat installieren</title>
<style>body{font-family:system-ui,sans-serif;background:#0a0b10;color:#e9ecf5;margin:0;padding:56px 24px 24px;line-height:1.6}
.build{position:fixed;bottom:16px;right:20px;font-size:12px;color:#8d93a8;font-variant-numeric:tabular-nums}
h1{font-size:20px}h2{font-size:15px;margin-top:26px;color:#aab3cc}a.button{display:inline-block;margin:14px 0;padding:14px 22px;
border-radius:12px;background:#7aa2ff;color:#0a0b10;text-decoration:none;font-weight:600}code{background:#171b26;padding:2px 6px;border-radius:5px}
ol{padding-left:20px}li{margin-bottom:8px}</style></head><body>
<main class="setup-body">
<h1>__AVATAR_NAME__ auf diesem Ger&auml;t freischalten</h1>
<p>Ein Browser gibt Mikrofon und Webcam nur auf einer sicheren Verbindung frei. Daf&uuml;r braucht dieses
Ger&auml;t einmalig das Zertifikat des lokalen Servers.</p>
<a class="button" href="/ca.crt">Zertifikat herunterladen</a>
<h2>Android</h2>
<ol><li>Datei herunterladen (bleibt im Ordner Downloads).</li>
<li>Einstellungen, Sicherheit, Weitere Sicherheitseinstellungen, Verschl&uuml;sselung und Anmeldedaten,
Zertifikat installieren, <b>CA-Zertifikat</b>.</li>
<li>Warnhinweis best&auml;tigen, Datei ausw&auml;hlen.</li>
<li>Danach <code>__EXTERNAL_URL__</code> &ouml;ffnen.</li></ol>
<h2>iPhone</h2>
<ol><li>Datei herunterladen und &ouml;ffnen, Profil installieren (Einstellungen, Allgemein, VPN und Ger&auml;teverwaltung).</li>
<li>Einstellungen, Allgemein, Info, Zertifikatsvertrauen, den Eintrag <b>Nora Local CA</b> aktivieren.</li>
<li>Danach <code>__EXTERNAL_URL__</code> &ouml;ffnen.</li></ol>
<h2>Zertifikat wieder entfernen</h2>
<p>Das Zertifikat kann jederzeit wieder gel&ouml;scht werden. Danach zeigt der Browser beim &Ouml;ffnen
von <code>__EXTERNAL_URL__</code> wieder eine Warnung, die Seite selbst funktioniert weiter.</p>
<p><b>Android:</b></p>
<ol><li>Einstellungen, Sicherheit, Weitere Sicherheitseinstellungen, Verschl&uuml;sselung und Anmeldedaten,
Zertifikate, <b>Benutzerzertifikate</b> (je nach Android-Version auch &bdquo;CA-Zertifikate&ldquo; oder
&bdquo;Vertrauensw&uuml;rdige Anmeldedaten&ldquo;).</li>
<li>Eintrag <b>Nora Local CA</b> antippen und <b>Entfernen</b> bzw. <b>L&ouml;schen</b> w&auml;hlen;
die Warnung best&auml;tigen.</li>
<li>Falls Chromium/Chrome das Profil separat verwaltet: Browser-Einstellungen, Datenschutz und Sicherheit,
Sicherheit, Zertifikatsverwaltung, CA-Zertifikate, Eintrag l&ouml;schen.</li></ol>
<p><b>iPhone:</b></p>
<ol><li>Einstellungen, Allgemein, VPN und Ger&auml;teverwaltung.</li>
<li>Profil <b>Nora Local CA</b> &ouml;ffnen und <b>Profil entfernen</b> w&auml;hlen.</li>
<li>Damit ist auch das Zertifikatsvertrauen (Allgemein, Info, Zertifikatsvertrauen) entfernt.</li></ol>
<p style="color:#8d93a8;font-size:13px">Ohne Zertifikat funktioniert die Seite &uuml;ber http weiter,
nur Mikrofon und Webcam bleiben gesperrt.</p>
</main>
<div class="build">Build __BUILD__</div>
</body></html>"""


@app.get("/setup")
async def setup_page():
    from fastapi.responses import HTMLResponse

    return HTMLResponse(
        SETUP_HTML.replace("__BUILD__", str(BUILD))
        .replace("__AVATAR_NAME__", _html_escape(_avatar_name()))
        .replace("__EXTERNAL_URL__", _html_escape(_external_url()))
    )


@app.get("/ca.crt")
async def ca_file() -> FileResponse:
    return FileResponse(str(ROOT / "certs" / "ca.crt"),
                        media_type="application/x-x509-ca-cert",
                        filename="nora-ca.crt")


VIDEO_JOBS: dict[str, dict] = {}
VIDEO_TASKS: dict[str, asyncio.Task] = {}
VIDEO_LOCK = asyncio.Lock()
VIDEO_DIR = ROOT / "videos"
VIDEO_DIR.mkdir(parents=True, exist_ok=True)
_VIDEO_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}\.mp4$")
SADTALKER_SRC = ROOT / "models" / "sadtalker" / "src"
VIDEO_JOB_TTL_S = 3600.0
VIDEO_JOB_MAX = 200
VIDEO_KEEP_MP4 = 20
VIDEO_KEEP_DAYS = 7.0


def _prune_video_jobs() -> None:
    """Keep only recent finished video jobs (V5); active jobs are untouched."""
    now = time.time()
    for job_id, job in list(VIDEO_JOBS.items()):
        if job.get("status") in ("done", "error"):
            age = now - float(job.get("finished") or job.get("created") or now)
            if age > VIDEO_JOB_TTL_S:
                VIDEO_JOBS.pop(job_id, None)
                VIDEO_TASKS.pop(job_id, None)
    if len(VIDEO_JOBS) > VIDEO_JOB_MAX:
        finished = sorted(
            ((jid, job) for jid, job in VIDEO_JOBS.items()
             if job.get("status") in ("done", "error")),
            key=lambda item: float(item[1].get("finished") or item[1].get("created") or 0))
        for job_id, _job in finished[:max(0, len(VIDEO_JOBS) - VIDEO_JOB_MAX)]:
            VIDEO_JOBS.pop(job_id, None)
            VIDEO_TASKS.pop(job_id, None)


def _cleanup_video_job_temps(job_id: str) -> None:
    """Delete intermediate files of one finished/aborted video job (V4)."""
    for path in list(VIDEO_DIR.glob(f"{job_id}_*")):
        try:
            if path.is_dir():
                shutil.rmtree(path, ignore_errors=True)
            else:
                path.unlink(missing_ok=True)
        except OSError:
            pass
    try:
        (VIDEO_DIR / f"{job_id}.wav").unlink(missing_ok=True)
        outdir = VIDEO_DIR / job_id
        if outdir.is_dir():
            shutil.rmtree(outdir, ignore_errors=True)
    except OSError:
        pass


def _prune_video_files() -> None:
    """Keep the newest 20 MP4s and anything younger than 7 days (V4)."""
    now = time.time()
    cutoff = now - VIDEO_KEEP_DAYS * 86400
    try:
        mp4s = sorted(VIDEO_DIR.glob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return
    for index, path in enumerate(mp4s):
        try:
            if index >= VIDEO_KEEP_MP4 and path.stat().st_mtime < cutoff:
                path.unlink(missing_ok=True)
        except OSError:
            pass
    active = {jid for jid, job in VIDEO_JOBS.items()
              if job.get("status") not in ("done", "error")}
    for path in list(VIDEO_DIR.iterdir()):
        try:
            if path.name in active or path.stat().st_mtime >= cutoff:
                continue
            if path.is_dir():
                shutil.rmtree(path, ignore_errors=True)
            elif (path.suffix.lower() in (".wav", ".png")
                  or path.name.endswith(("_raw.mp4", "_gpen.mp4", "_gfpgan.mp4"))):
                path.unlink(missing_ok=True)
        except OSError:
            pass


async def _remux_faststart(source: Path, target: Path) -> bool:
    """Remux an AVTR-1 H.264/AAC file for web playback without re-encoding (V2)."""
    if source.resolve() == target.resolve():
        return target.exists() and target.stat().st_size >= 10000
    target.unlink(missing_ok=True)
    try:
        proc = await asyncio.create_subprocess_exec(
            FFMPEG, "-v", "error", "-y", "-i", str(source),
            "-map", "0:v:0", "-map", "0:a:0?", "-c", "copy",
            "-movflags", "+faststart", str(target),
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW)
        try:
            await asyncio.wait_for(proc.wait(), timeout=30)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
    except Exception:  # noqa: BLE001
        pass
    if target.exists() and target.stat().st_size >= 10000:
        return True
    # Last-resort byte copy also avoids a second encode if ffmpeg is unavailable.
    try:
        shutil.copyfile(source, target)
    except OSError:
        return False
    return target.exists() and target.stat().st_size >= 10000

# --- cached SadTalker service (models stay loaded while the browser is open) ---
SADTALKER_URL = "http://127.0.0.1:8792"
# SadTalker is only needed for video mode; prewarm: false keeps it off until a
# video job actually needs it (live mode only uses lipsync_worker + server).
_SADTALKER_PROFILE = (((CFG.get("video") or {}).get("engine") or {}).get("profiles") or {}).get("sadtalker") or {}
SADTALKER_PREWARM = bool(_SADTALKER_PROFILE.get("prewarm", True))
_WARMED = False
_START_LOCK = asyncio.Lock()
SADTALKER_SCRIPT = ROOT / "server" / "sadtalker_worker.py"
SADTALKER_PY = ROOT / "venv" / "Scripts" / "pythonw.exe"
SADTALKER_PID = ROOT / "logs" / "sadtalker.pid"
SADTALKER_LAST_PING = 0.0
SADTALKER_GRACE_S = 180
_SADTALKER_PROC: subprocess.Popen | None = None


async def sadtalker_healthy() -> bool:
    try:
        async with httpx.AsyncClient(timeout=1.5) as client:
            r = await client.get(SADTALKER_URL + "/health")
            return r.status_code == 200 and r.json().get("ok") is True
    except Exception:  # noqa: BLE001
        return False


async def start_sadtalker() -> bool:
    """Start the cached SadTalker once and wait until its models are ready."""
    global _SADTALKER_PROC
    async with _START_LOCK:
        if await sadtalker_healthy():
            return True
        proc = _SADTALKER_PROC
        if proc is None or proc.poll() is not None:
            _SADTALKER_PROC = None
            try:
                with open(ROOT / "logs" / "sadtalker.out", "ab") as log:
                    proc = subprocess.Popen(
                        f'"{SADTALKER_PY}" -u "{SADTALKER_SCRIPT}"',
                        cwd=str(SADTALKER_SRC), stdout=log, stderr=subprocess.STDOUT,
                        creationflags=(subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
                                               | CREATE_NO_WINDOW))
                _SADTALKER_PROC = proc
            except Exception as exc:  # noqa: BLE001
                print(f"[sadtalker] start failed: {exc}", flush=True)
                return False
        for _ in range(60):
            if proc.poll() is not None:
                _SADTALKER_PROC = None
                print(f"[sadtalker] exited during startup (code {proc.returncode})", flush=True)
                return False
            await asyncio.sleep(2)
            if await sadtalker_healthy():
                return True
        return False


def _stop_nora_listener(port: int) -> bool:
    """Kill only a listener whose executable belongs to this Nora installation."""
    try:
        import psutil

        allowed = (
            (ROOT / "venv").resolve(),
            (ROOT / "python").resolve(),
            (ROOT / "server" / "whisper").resolve(),
        )
        for conn in psutil.net_connections(kind="tcp"):
            if conn.status != psutil.CONN_LISTEN or not conn.pid:
                continue
            local_port = getattr(conn, "lport", None)
            if local_port is None:
                laddr = getattr(conn, "laddr", None)
                local_port = getattr(laddr, "port", None)
            if local_port != port:
                continue
            try:
                proc = psutil.Process(conn.pid)
                exe = Path(proc.exe()).resolve()
                if any(exe.is_relative_to(root) for root in allowed):
                    proc.kill()
                    return True
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
    except Exception as exc:  # noqa: BLE001
        STATS["last_error"] = f"stop listener {port}: {exc}"
    return False


def _nora_script_processes(script_name: str) -> list:
    """Find only Nora-owned worker processes (including launchers still loading)."""
    try:
        import psutil

        allowed = ((ROOT / "venv").resolve(), (ROOT / "python").resolve())
        needle = ("/server/" + script_name).lower()
        found = []
        for proc in psutil.process_iter(["pid", "exe", "cmdline"]):
            try:
                exe = Path(proc.info.get("exe") or "").resolve()
                if not exe or not any(exe.is_relative_to(root) for root in allowed):
                    continue
                cmdline = " ".join(proc.info.get("cmdline") or []).replace("\\", "/").lower()
                if needle in cmdline:
                    found.append(proc)
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess, OSError):
                continue
        return found
    except Exception:  # noqa: BLE001
        return []


def _stop_nora_script_processes(script_name: str) -> None:
    for proc in _nora_script_processes(script_name):
        try:
            proc.kill()
        except Exception:  # noqa: BLE001
            pass


def stop_sadtalker() -> None:
    """Stop by port, never by a stale pid: a reused pid once killed the lip-sync
    worker when the browser sent /api/video/bye after the service was already gone."""
    global _SADTALKER_PROC
    _stop_nora_listener(8792)
    if _SADTALKER_PROC is not None and _SADTALKER_PROC.poll() is None:
        try:
            _SADTALKER_PROC.terminate()
        except Exception:  # noqa: BLE001
            pass
    _SADTALKER_PROC = None
    try:
        SADTALKER_PID.unlink(missing_ok=True)
    except Exception:  # noqa: BLE001
        pass


async def sadtalker_watchdog() -> None:
    """Keep the service running until the hard stop (scripts\\stop_all.cmd).

    The page ping used to stop SadTalker 180 s after the browser closed; the
    services now stay warm (models loaded) until stop_all runs."""
    return


def stop_lipsync_worker() -> None:
    """The 10 GB card cannot hold SadTalker, GPEN and Wav2Lip at once."""
    _stop_nora_listener(8790)
    # Also stop a worker that is still loading its models and therefore not yet
    # listening on 8790. Otherwise it finishes loading beside AVTR-1 and its
    # VRAM/RAM pressure makes the video render several times slower.
    _stop_nora_script_processes("lipsync_worker.py")


def start_lipsync_worker() -> None:
    try:
        if _nora_script_processes("lipsync_worker.py"):
            return  # already running or still loading; never spawn duplicates
        log = open(ROOT / "logs" / "lipsync.out", "ab")
        subprocess.Popen(
            f'"{SADTALKER_PY}" -u "{ROOT / "server" / "lipsync_worker.py"}"',
            cwd=str(ROOT), stdout=log, stderr=subprocess.STDOUT,
            creationflags=(subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
                                   | CREATE_NO_WINDOW))
    except Exception:  # noqa: BLE001
        pass


def video_engine() -> tuple[str, dict]:
    video = CFG.get("video") or {}
    eng = video.get("engine")
    if isinstance(eng, dict):
        name = str(eng.get("profile") or "sadtalker")
        prof = dict((eng.get("profiles") or {}).get(name) or {})
    else:
        name = str(eng or "sadtalker")
        prof = {}
    if not prof:
        prof = {"type": name}
    return name, prof


def video_enhancer() -> tuple[str, dict]:
    """Configured video enhancer: {"profile": name, "profiles": {name: {...}}}."""
    node = (CFG.get("video") or {}).get("enhancer", "gfpgan")
    if isinstance(node, dict):
        name = str(node.get("profile") or "gfpgan")
        return name, dict((node.get("profiles") or {}).get(name) or {})
    return str(node), {"type": str(node)}


def lipsync_architecture() -> str:
    ls = CFG.get("lipsync") or {}
    name = str(ls.get("profile") or "wav2lip")
    prof = (ls.get("profiles") or {}).get(name) or {}
    return str(prof.get("architecture") or ls.get("architecture") or "wav2lip")


def ensure_gfpgan_weights(model: str | None) -> None:
    """SadTalker loads GFPGAN from its own weights folder: keep it in sync with
    the model path of the active video-enhancer profile."""
    if not model:
        return
    src = resolve_path(model)
    dst = SADTALKER_SRC / "gfpgan" / "weights" / "GFPGANv1.4.pth"
    try:
        if src.exists() and (not dst.exists()
                             or dst.stat().st_size != src.stat().st_size):
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
    except Exception:  # noqa: BLE001
        pass


def sadtalker_cmd(wav: Path, outdir: Path, prof: dict | None = None,
                  reference: Path | None = None) -> list[str]:
    py = str(ROOT / "venv" / "Scripts" / "python.exe")
    if prof is None:
        _name, prof = video_engine()
    _name, enh_prof = video_enhancer()
    enhancer = str(enh_prof.get("type") or _name)
    # SadTalker renders raw; the configured enhancer runs afterwards in the app
    # (gpen_video.py / gfpgan_video.py), for both renderers alike
    sad_enhancer = "none"
    reference = resolve_path(reference or prof.get("reference") or (ROOT / "assets" / "src" / "avatar_base.png"))
    checkpoint = resolve_path(prof.get("checkpoint") or (ROOT / "models" / "sadtalker" / "checkpoints"))
    bfm_folder = resolve_path(prof.get("bfm_folder") or (checkpoint / "BFM_Fitting"))
    args = [
        py, str(ROOT / "scripts" / "sadtalker_cli.py"),
        "--driven_audio", str(wav),
        "--source_image", str(reference),
        "--result_dir", str(outdir),
        "--enhancer", sad_enhancer,
        "--checkpoint_dir", str(checkpoint),
        "--bfm_folder", str(bfm_folder),
    ]
    if bool(prof.get("still", True)):
        args += ["--still"]
    if prof.get("preprocess"):
        args += ["--preprocess", str(prof["preprocess"])]
    if prof.get("size") is not None:
        args += ["--size", str(int(prof["size"]))]
    if prof.get("pose_style") is not None:
        args += ["--pose_style", str(int(prof["pose_style"]))]
    if prof.get("expression_scale") is not None:
        args += ["--expression_scale", str(float(prof["expression_scale"]))]
    if prof.get("batch_size") is not None:
        args += ["--batch_size", str(int(prof["batch_size"]))]
    return args


async def _video_progress_ticker(job: dict, log_path: Path | None = None,
                                 start_offset: int = 0) -> None:
    """Follow the real SadTalker tqdm percentages in its stdout log.

    The render itself has no HTTP progress callback. SadTalker writes its
    `Face Renderer:: NN%` / `seamlessClone:: NN%` bars to the worker log, so
    reading only bytes appended after this job starts gives the UI real motion
    instead of an estimate that sticks at 80 % for minutes.
    """
    offset = max(0, start_offset)
    while True:
        try:
            if log_path is not None and log_path.exists() and log_path.stat().st_size > offset:
                with open(log_path, "rb") as fh:
                    fh.seek(offset)
                    raw = fh.read()
                offset += len(raw)
                matches = re.findall(rb"(\d{1,3})%", raw)
                if matches:
                    percent = max(0, min(100, int(matches[-1])))
                    job["progress"] = max(int(job.get("progress", 20)),
                                          20 + int(percent * 0.6))
        except Exception:  # noqa: BLE001
            pass
        await asyncio.sleep(1.0)


def _video_target_dims(job: dict) -> tuple[int, int]:
    """Match the reference/viewport aspect; long side is 900, both even."""
    rw = int(job.get("reference_width") or 0)
    rh = int(job.get("reference_height") or 0)
    if rw <= 0 or rh <= 0:
        return 900, 900
    scale = 900.0 / max(rw, rh)
    w = max(2, int(round(rw * scale)))
    h = max(2, int(round(rh * scale)))
    return w - (w % 2), h - (h % 2)


async def _encode_final_video(raw: Path, target: Path, width: int = 900, height: int = 900) -> bool:
    """Encode the final H.264 with NVENC (CUDA) and fall back to x264."""
    base = [FFMPEG, "-v", "error", "-y"]
    tail = ["-vf", f"scale={width}:{height}:flags=lanczos", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", "-c:a", "aac", "-b:a", "128k", str(target)]
    attempts = [
        base + ["-hwaccel", "cuda", "-i", str(raw), "-c:v", "h264_nvenc",
                "-preset", "p4", "-tune", "hq", "-rc", "vbr", "-cq", "20",
                "-b:v", "0"] + tail,
        base + ["-i", str(raw), "-c:v", "libx264", "-crf", "20",
                "-preset", "veryfast"] + tail,
    ]
    for args in attempts:
        target.unlink(missing_ok=True)
        proc = await asyncio.create_subprocess_exec(
            *args, stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW)
        await proc.wait()
        if target.exists() and target.stat().st_size >= 10000:
            return True
    return False


async def _poll_avtr1_progress(job: dict, url: str, bridge_job_id: str) -> None:
    """Map the AVTR bridge's 0–100 % progress onto Nora's 20–80 % render band."""
    while True:
        try:
            resp = await http_client().get(f"{url}/progress",
                                           params={"id": bridge_job_id}, timeout=2)
            if resp.status_code == 200:
                data = resp.json()
                value = max(0, min(100, int(data.get("progress") or 0)))
                mapped = 20 + int(value * 0.6)
                if mapped > int(job.get("progress") or 20):
                    job["progress"] = mapped
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            pass
        await asyncio.sleep(0.4)


async def render_avtr1(job_id: str, wav_path: Path, outdir: Path,
                       profile: dict, reference_path: Path | None,
                       job: dict, *, out_name: str = "avtr1.mp4",
                       job_suffix: str = "avtr1",
                       default_url: str = "http://127.0.0.1:8798",
                       optimized: bool = False) -> Path:
    """Render one Nora video job through the AVTR-1 bridge in WSL2.

    The bridge receives the current browser canvas reference, so every device
    viewport is rendered with its own image and native resolution.  The
    pre-existing video-mode / Wav2Lip lifecycle is managed by video_worker and
    is intentionally not changed here.
    """
    if reference_path is None or not Path(reference_path).is_file():
        raise RuntimeError("AVTR-1 needs the current browser reference image")
    url = str(profile.get("url") or default_url).rstrip("/")
    bridge_job_id = f"{job_id}_{job_suffix}"
    out_path = outdir / out_name
    job["bridge_job_id"] = bridge_job_id
    job["bridge_url"] = url
    payload = {
        "job_id": bridge_job_id,
        "wav": str(wav_path),
        "out": str(out_path),
        "reference": str(reference_path),
        "background": str(profile.get("background") or "plain_white"),
    }
    if optimized:
        try:
            fps = int(profile.get("fps", 17))
        except (TypeError, ValueError) as exc:
            raise RuntimeError("avtr1-optimized fps must be an integer") from exc
        if not 1 <= fps <= 60:
            raise RuntimeError("avtr1-optimized fps must be between 1 and 60")
        payload["fps"] = fps
    progress_task = asyncio.create_task(
        _poll_avtr1_progress(job, url, bridge_job_id))
    try:
        try:
            resp = await http_client().post(
                f"{url}/generate", json=payload,
                timeout=float(profile.get("timeout_s") or 300))
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(f"AVTR-1 bridge not reachable at {url}: {exc}") from exc
        if resp.status_code != 200:
            detail = resp.text[-600:]
            raise RuntimeError(f"AVTR-1 bridge error {resp.status_code}: {detail}")
        try:
            data = resp.json()
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError("AVTR-1 bridge returned invalid JSON") from exc
        if not data.get("ok"):
            raise RuntimeError(f"AVTR-1 bridge: {data.get('error') or data.get('detail')}")
        timings = job.setdefault("timings", {})
        for source_key, target_key in (
            ("total_s", "bridge_total_ms"), ("seconds", "bridge_render_ms"),
            ("pipeline_load_s", "bridge_pipeline_load_ms"),
            ("avatar_load_s", "bridge_avatar_load_ms"),
        ):
            if data.get(source_key) is not None:
                timings[target_key] = round(float(data[source_key]) * 1000)
        if data.get("avg_chunk_ms") is not None:
            timings["bridge_avg_chunk_ms"] = round(float(data["avg_chunk_ms"]), 1)
        if optimized and data.get("fps") is not None:
            job["fps"] = int(data["fps"])
        candidate = Path(data.get("video") or out_path)
        if not candidate.is_file():
            raise RuntimeError("AVTR-1 bridge did not create a video")
        return candidate
    finally:
        progress_task.cancel()
        try:
            await progress_task
        except BaseException:  # noqa: BLE001
            pass


_DEFAULT_VIDEO_PERSONAS = {
    "avtr1": "",
    "sadtalker": "",
}


def _video_extra_persona(engine: str, profile: dict | None = None) -> str:
    """Per-engine-profile answer guidance appended only to video prompts."""
    if profile is None:
        name, active = video_engine()
        if engine in (name, str(active.get("type") or name).lower()):
            profile = active
        else:
            profiles = ((CFG.get("video") or {}).get("engine") or {}).get("profiles") or {}
            for profile_name, candidate in profiles.items():
                if not isinstance(candidate, dict):
                    continue
                if engine in (profile_name, str(candidate.get("type") or profile_name).lower()):
                    profile = candidate
                    break
    if isinstance(profile, dict):
        value = profile.get("system_prompt")
        if isinstance(value, str):
            # An explicit empty string disables the extra guidance.
            return value.strip()
    return _DEFAULT_VIDEO_PERSONAS["avtr1" if engine in ("avtr1", "avtr1-win", "avtr1-optimized") else "sadtalker"]


async def video_worker(job_id: str, text: str) -> None:
    job = VIDEO_JOBS[job_id]
    job.setdefault("timings", {})
    reference_path = Path(job["reference"]) if job.get("reference") else None
    vision_image = None
    if job.get("vision_image"):
        try:
            vision_path = Path(job["vision_image"])
            vision_mime = job.get("vision_image_mime") or "image/jpeg"
            vision_image = ("data:" + vision_mime + ";base64," +
                            base64.b64encode(vision_path.read_bytes()).decode("ascii"))
        except Exception:  # noqa: BLE001
            vision_image = None
    t0 = time.perf_counter()
    gpu_t0: float | None = None
    try:
        job["status"] = "thinking"
        job["progress"] = 5
        segments: list[dict] = []

        async def collect(msg: dict) -> None:
            if msg.get("type") == "segment":
                segments.append(msg)

        async def sink(_chunk: bytes) -> None:
            return None

        _eng_name, _eng_prof = video_engine()
        engine = str(_eng_prof.get("type") or _eng_name).lower()
        t_llm = time.perf_counter()
        reply = await run_turn(text, collect, sink, extra_persona=_video_extra_persona(engine, _eng_prof),
                               image=vision_image, tts=False)
        job["timings"]["llm_ms"] = round((time.perf_counter() - t_llm) * 1000)
        if job.get("cancelled"):
            raise RuntimeError("cancelled by newer video turn")
        # one single Piper run for the whole answer: the per-sentence fragments
        # are fine for streaming playback but produce uneven audio in a video
        t_tts = time.perf_counter()
        pcm = bytearray()
        async for chunk in tts_stream(reply):
            pcm.extend(chunk)
        pcm = await stretch_audio(bytes(pcm))
        job["timings"]["tts_ms"] = round((time.perf_counter() - t_tts) * 1000)
        if not pcm:
            raise RuntimeError("no audio generated")
        job["reply"] = reply

        if job.get("cancelled"):
            raise RuntimeError("cancelled by newer video turn")
        wav_path = VIDEO_DIR / f"{job_id}.wav"
        with wave.open(str(wav_path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(RATE)
            wf.writeframes(pcm)

        t_lock = time.perf_counter()
        async with VIDEO_LOCK:
            if job.get("cancelled"):
                raise RuntimeError("cancelled by newer video turn")
            job["timings"]["lock_wait_ms"] = round((time.perf_counter() - t_lock) * 1000)
            gpu_t0 = time.perf_counter()

            job["status"] = "rendering"
            job["audio_s"] = round(len(pcm) / (RATE * 2), 1)
            job["progress"] = 20
            # Video mode owns the GPU: the mode endpoint already stopped every
            # lipsync worker. Only scan/stop here if runtime lip-sync is still
            # armed (direct API use / a toggle race) — psutil.process_iter is
            # expensive (~3 s in the observed system), so do not pay it per job.
            if LIPSYNC_ON:
                stop_lipsync_worker()
            outdir = VIDEO_DIR / job_id
            outdir.mkdir(parents=True, exist_ok=True)
            _enh_name, _enh_prof = video_enhancer()
            if str(_enh_prof.get("type") or _enh_name).lower() == "gfpgan":
                ensure_gfpgan_weights(_enh_prof.get("model"))
            candidate: Path | None = None
            progress_task = None
            if engine == "avtr1":
                candidate = await render_avtr1(
                    job_id, wav_path, VIDEO_DIR, _eng_prof, reference_path, job,
                    out_name=f"{job_id}.mp4")
            elif engine == "avtr1-win":
                candidate = await render_avtr1(
                    job_id, wav_path, outdir, _eng_prof, reference_path, job,
                    out_name="avtr1-win.mp4", job_suffix="avtr1_win",
                    default_url="http://127.0.0.1:8799")
            elif engine == "avtr1-optimized":
                candidate = await render_avtr1(
                    job_id, wav_path, outdir, _eng_prof, reference_path, job,
                    out_name="avtr1-optimized.mp4", job_suffix="avtr1_optimized",
                    default_url="http://127.0.0.1:8800", optimized=True)
            else:
                # SadTalker has no HTTP progress callback; its tqdm bars go to
                # logs/sadtalker.out. Read only the part written after this job
                # starts so progress cannot be confused with an older render.
                try:
                    st_log = ROOT / "logs" / "sadtalker.out"
                    st_start = st_log.stat().st_size if st_log.exists() else 0
                except Exception:  # noqa: BLE001
                    st_log, st_start = None, 0
                progress_task = asyncio.create_task(
                    _video_progress_ticker(job, st_log, st_start))
            try:
                if engine == "sadtalker" and (await sadtalker_healthy() or await start_sadtalker()):
                    try:
                        request = {"wav": str(wav_path), "outdir": str(outdir)}
                        if reference_path is not None:
                            request["reference"] = str(reference_path)
                        resp = await http_client().post(
                            SADTALKER_URL + "/generate",
                            json=request, timeout=900)
                        data = resp.json()
                        if data.get("ok"):
                            candidate = Path(data["video"])
                    except Exception:  # noqa: BLE001
                        candidate = None
                if engine == "sadtalker" and (candidate is None or not candidate.exists()):
                    proc = _SADTALKER_PROC
                    if proc is not None and proc.poll() is None:
                        raise RuntimeError("SadTalker startet noch; bitte später erneut versuchen")
                    # fallback: the classic one-shot CLI (loads the models again)
                    proc = await asyncio.create_subprocess_exec(
                        *sadtalker_cmd(wav_path, outdir, _eng_prof, reference_path),
                        cwd=str(SADTALKER_SRC),
                        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
                        creationflags=CREATE_NO_WINDOW)
                    await proc.wait()
                    found = sorted(outdir.rglob("*_full.mp4")) or sorted(outdir.rglob("*.mp4"))
                    candidate = found[0] if found else None
            finally:
                if progress_task is not None:
                    progress_task.cancel()
                    try:
                        await progress_task
                    except BaseException:  # noqa: BLE001
                        pass
            if job.get("cancelled"):
                raise RuntimeError("cancelled by newer video turn")
            job["progress"] = max(int(job.get("progress", 20)), 80)
            if candidate is None or not candidate.exists():
                raise RuntimeError(f"{engine} did not create a video")
            target = VIDEO_DIR / f"{job_id}.mp4"
            enh_name, enh_prof = video_enhancer()
            enhancer = str(enh_prof.get("type") or enh_name)
            enh_l = enhancer.lower()
            if engine in ("avtr1", "avtr1-win", "avtr1-optimized") and enh_l == "none":
                # AVTR-1 already delivers H.264/AAC at the requested native size.
                # Do not scale/transcode again: only add faststart for the browser.
                if not await _remux_faststart(candidate, target):
                    raise RuntimeError("AVTR-1 video could not be remuxed")
                job["progress"] = 100
                job["status"] = "done"
                job["video"] = f"/video/{job_id}.mp4"
                job["seconds"] = round(time.perf_counter() - t0, 1)
                return
            raw = VIDEO_DIR / f"{job_id}_raw.mp4"
            raw.write_bytes(candidate.read_bytes())
            job["progress"] = max(int(job.get("progress", 80)), 85)
            if (enh_l.startswith("gpen") or enh_l.startswith("gfpgan-rt")
                    or enh_l.startswith("restoreformer") or enh_l.startswith("codeformer")):
                # the render ran without an enhancer; restore the face ourselves
                # (the profile picks model and blend)
                gpen_out = VIDEO_DIR / f"{job_id}_gpen.mp4"
                gpen_args = [
                    str(ROOT / "venv" / "Scripts" / "python.exe"),
                    str(ROOT / "scripts" / "gpen_video.py"), str(raw), str(gpen_out),
                ]
                if enh_prof.get("model"):
                    gpen_args += ["--model", str(resolve_path(enh_prof["model"]))]
                if enh_prof.get("blend") is not None:
                    gpen_args += ["--blend", str(enh_prof["blend"])]
                if enh_prof.get("fidelity") is not None:
                    gpen_args += ["--fidelity", str(enh_prof["fidelity"])]
                if enh_prof.get("trt_fp16") is False:
                    gpen_args += ["--trt-fp32"]
                if job.get("reference_box") and job.get("reference_width"):
                    gpen_args += ["--box", *[str(int(v)) for v in job["reference_box"]],
                                  "--box-width", str(int(job["reference_width"]))]
                gp = await asyncio.create_subprocess_exec(
                    *gpen_args, cwd=str(ROOT),
                    stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
                    creationflags=CREATE_NO_WINDOW)
                await gp.wait()
                if gpen_out.exists() and gpen_out.stat().st_size > 10000:
                    raw = gpen_out
                job["progress"] = max(int(job.get("progress", 85)), 92)
            elif enhancer.lower().startswith("gfpgan"):
                # the render ran without an enhancer; GFPGAN restores the face
                # afterwards (same restorer settings as the live worker)
                gf_out = VIDEO_DIR / f"{job_id}_gfpgan.mp4"
                gf_args = [
                    str(ROOT / "venv" / "Scripts" / "python.exe"),
                    str(ROOT / "scripts" / "gfpgan_video.py"), str(raw), str(gf_out),
                ]
                if enh_prof.get("model"):
                    gf_args += ["--model", str(resolve_path(enh_prof["model"]))]
                if enh_prof.get("weight") is not None:
                    gf_args += ["--weight", str(enh_prof["weight"])]
                if enh_prof.get("blend") is not None:
                    gf_args += ["--blend", str(enh_prof["blend"])]
                if job.get("reference_box") and job.get("reference_width"):
                    gf_args += ["--box", *[str(int(v)) for v in job["reference_box"]],
                                "--box-width", str(int(job["reference_width"]))]
                gf = await asyncio.create_subprocess_exec(
                    *gf_args, cwd=str(ROOT),
                    stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
                    creationflags=CREATE_NO_WINDOW)
                await gf.wait()
                if gf_out.exists() and gf_out.stat().st_size > 10000:
                    raw = gf_out
                job["progress"] = max(int(job.get("progress", 85)), 92)
            # OpenCV writes mp4v in the no-enhancer path, which browsers refuse;
            # always deliver H.264 with faststart. NVENC/CUDA is tried first
            # (hardware encoding); libx264 is the compatibility fallback.
            video_w, video_h = _video_target_dims(job)
            await _encode_final_video(raw, target, video_w, video_h)
            if not target.exists() or target.stat().st_size < 10000:
                target.write_bytes(raw.read_bytes())
            raw.unlink(missing_ok=True)
            job["progress"] = 100
            job["status"] = "done"
            job["video"] = f"/video/{job_id}.mp4"
            job["seconds"] = round(time.perf_counter() - t0, 1)
    except Exception as exc:  # noqa: BLE001
        job["status"] = "error"
        job["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        job["finished"] = time.time()
        if gpu_t0 is not None:
            job["timings"]["gpu_phase_ms"] = round((time.perf_counter() - gpu_t0) * 1000)
        job["timings"]["total_ms"] = round((time.perf_counter() - t0) * 1000)
        vision_path = job.pop("vision_image", None)
        job.pop("vision_image_mime", None)
        if vision_path:
            Path(vision_path).unlink(missing_ok=True)
        _cleanup_video_job_temps(job_id)
        _prune_video_jobs()
        _prune_video_files()


def _reference_png(raw: bytes) -> tuple[int, int] | None:
    """Return PNG dimensions without requiring Pillow in the server venv."""
    if len(raw) < 24 or raw[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    return int.from_bytes(raw[16:20], "big"), int.from_bytes(raw[20:24], "big")


def _vision_image(value: object) -> tuple[str, bytes, str] | None:
    """Validate a browser data URL and return (data_url, raw_bytes, mime)."""
    if not value:
        return None
    if not isinstance(value, str):
        raise ValueError("image must be a data URL")
    text = value.strip()
    if not text.startswith("data:image/"):
        raise ValueError("image must be a JPEG/PNG/WebP data URL")
    header, sep, payload = text.partition(",")
    if not sep:
        raise ValueError("invalid image data URL")
    mime = header[5:].split(";", 1)[0].lower()
    if mime == "image/jpg":
        mime = "image/jpeg"
    if mime not in ("image/jpeg", "image/png", "image/webp"):
        raise ValueError("unsupported image type")
    try:
        raw = base64.b64decode(payload, validate=True)
    except Exception as exc:  # noqa: BLE001
        raise ValueError("invalid image base64") from exc
    if not raw or len(raw) > VISION_MAX_BYTES:
        raise ValueError(f"image must be 0-{VISION_MAX_BYTES} bytes")
    if mime == "image/jpeg" and not raw.startswith(b"\xff\xd8\xff"):
        raise ValueError("invalid JPEG data")
    if mime == "image/png" and not raw.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("invalid PNG data")
    if mime == "image/webp" and not (raw[:4] == b"RIFF" and raw[8:12] == b"WEBP"):
        raise ValueError("invalid WebP data")
    data_url = f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}"
    return data_url, raw, mime


def _base_face_box() -> list[int] | None:
    try:
        data = json.loads((ROOT / "logs" / "boxes.json").read_text(encoding="utf-8"))
        box = data.get("box")
        return [int(v) for v in box] if isinstance(box, list) and len(box) == 4 else None
    except Exception:  # noqa: BLE001
        return None


async def _cancel_bridge_job(job: dict) -> None:
    url = job.get("bridge_url")
    bridge_job_id = job.get("bridge_job_id")
    if not url or not bridge_job_id:
        return
    try:
        await http_client().post(f"{url}/cancel", json={"job_id": bridge_job_id}, timeout=3)
    except Exception:  # noqa: BLE001
        pass


@app.post("/api/video")
async def api_video(payload: dict) -> JSONResponse:
    _prune_video_jobs()
    _prune_video_files()
    text = (payload.get("text") or "").strip()
    if not text:
        return JSONResponse({"error": "empty text"}, status_code=400)
    job_id = uuid.uuid4().hex[:12]
    job = {"status": "queued", "progress": 0, "created": time.time(), "text": text}
    reference = payload.get("reference")
    if reference:
        try:
            encoded = str(reference).split(",", 1)[1]
            raw = base64.b64decode(encoded, validate=True)
            dims = _reference_png(raw)
            if dims is None or len(raw) > 16 * 1024 * 1024:
                raise ValueError("reference must be a PNG below 16 MB")
            ref_path = VIDEO_DIR / f"{job_id}_reference.png"
            ref_path.write_bytes(raw)
            job.update({"reference": str(ref_path), "reference_width": dims[0],
                        "reference_height": dims[1]})
            box = payload.get("reference_box")
            if isinstance(box, (list, tuple)) and len(box) == 4:
                job["reference_box"] = [max(0, int(v)) for v in box]
        except Exception as exc:  # noqa: BLE001
            return JSONResponse({"error": f"reference: {exc}"}, status_code=400)
    vision = payload.get("image")
    if vision:
        try:
            _url, raw_image, mime = _vision_image(vision)
            ext = {"image/jpeg": ".jpg", "image/png": ".png",
                   "image/webp": ".webp"}[mime]
            vision_path = VIDEO_DIR / f"{job_id}_vision{ext}"
            vision_path.write_bytes(raw_image)
            job.update({"vision_image": str(vision_path), "vision_image_mime": mime})
        except Exception as exc:  # noqa: BLE001
            return JSONResponse({"error": f"image: {exc}"}, status_code=400)
    for old_id, old_job in VIDEO_JOBS.items():
        if old_id != job_id and old_job.get("status") in ("queued", "thinking", "rendering"):
            old_job["cancelled"] = True
            if old_job.get("bridge_job_id"):
                asyncio.create_task(_cancel_bridge_job(old_job))
    VIDEO_JOBS[job_id] = job
    task = asyncio.create_task(video_worker(job_id, text))
    # V6: keep a strong reference until the worker is done (and clean it up).
    VIDEO_TASKS[job_id] = task

    def _forget_done(done_task: asyncio.Task, jid: str = job_id) -> None:
        if VIDEO_TASKS.get(jid) is done_task:
            VIDEO_TASKS.pop(jid, None)

    task.add_done_callback(_forget_done)
    return JSONResponse({"job": job_id})


@app.get("/api/video/ping")
async def api_video_ping() -> JSONResponse:
    """The page says 'I am still open' - keeps the cached SadTalker alive."""
    global SADTALKER_LAST_PING
    SADTALKER_LAST_PING = time.time()
    return JSONResponse({"ok": True, "running": await sadtalker_healthy()})


@app.post("/api/video/bye")
async def api_video_bye() -> JSONResponse:
    """Browser closed: keep the warm services running until the hard stop."""
    global SADTALKER_LAST_PING
    SADTALKER_LAST_PING = 0.0
    return JSONResponse({"ok": True})


@app.post("/api/video/mode")
async def api_video_mode(payload: dict) -> JSONResponse:
    """Video mode hard-stops every lipsync worker; leaving it enables and starts one."""
    global LIPSYNC_ON
    enabled = bool(payload.get("enabled"))
    if enabled:
        LIPSYNC_ON = False
        stop_lipsync_worker()
    else:
        LIPSYNC_ON = True
        start_lipsync_worker()
    return JSONResponse({"ok": True, "video_mode": enabled,
                         "lipsync_workers": len(_nora_script_processes("lipsync_worker.py"))})


@app.post("/api/video/prewarm")
async def api_video_prewarm(payload: dict) -> JSONResponse:
    """Warm the active AVTR-1 pipeline and avatar with the browser reference."""
    name, prof = video_engine()
    engine = str(prof.get("type") or name).lower()
    if engine not in ("avtr1", "avtr1-win", "avtr1-optimized"):
        return JSONResponse({"ok": True, "skipped": "not AVTR-1"})
    if not bool(prof.get("prewarm", False)):
        return JSONResponse({"ok": True, "skipped": "prewarm false"})
    reference_path = None
    reference_value = payload.get("reference")
    if isinstance(reference_value, str) and reference_value.startswith("data:image/png;base64,"):
        try:
            raw = base64.b64decode(reference_value.split(",", 1)[1], validate=True)
            dims = _reference_png(raw)
            if dims is None or len(raw) > 16 * 1024 * 1024:
                raise ValueError("reference must be a PNG below 16 MB")
            width, height = dims
            reference_path = VIDEO_DIR / f"_prewarm_reference_{width}x{height}.png"
            reference_path.write_bytes(raw)
        except Exception:
            reference_path = None
    if reference_path is None:
        try:
            width = max(8, int(payload.get("width") or 900))
            height = max(8, int(payload.get("height") or 900))
        except (TypeError, ValueError):
            return JSONResponse({"ok": False, "error": "invalid viewport"}, status_code=400)
    width -= width % 2
    height -= height % 2
    if engine == "avtr1-optimized":
        default_url = "http://127.0.0.1:8800"
    else:
        default_url = "http://127.0.0.1:8799" if engine == "avtr1-win" else "http://127.0.0.1:8798"
    url = str(prof.get("url") or default_url).rstrip("/")
    try:
        warm_payload = {"width": width, "height": height}
        if reference_path is not None:
            warm_payload["reference"] = str(reference_path)
        r = await http_client().post(f"{url}/warm", json=warm_payload, timeout=180)
        return JSONResponse({"ok": r.status_code == 200, "status": r.status_code,
                             "width": width, "height": height})
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"ok": False, "error": str(exc)[:200]})


@app.on_event("startup")
async def _startup() -> None:
    # warm the video services at server start instead of on the first request
    global _WARMED
    if _WARMED:  # uvicorn starts two servers (HTTP + HTTPS): only once
        return
    _WARMED = True
    if SADTALKER_PREWARM:
        asyncio.create_task(start_sadtalker())
    if STT_PREWARM:
        asyncio.create_task(_prewarm_whisper_server())
    asyncio.create_task(_prewarm_piper())


@app.on_event("shutdown")
async def _shutdown() -> None:
    global _WHISPER_SERVER_PROC, _WHISPER_SERVER_READY, _PIPER_PROC
    proc = _WHISPER_SERVER_PROC
    _WHISPER_SERVER_PROC = None
    _WHISPER_SERVER_READY = False
    if proc is not None and proc.returncode is None:
        proc.terminate()
        try:
            await asyncio.wait_for(proc.wait(), 5)
        except Exception:
            proc.kill()
    piper = _PIPER_PROC
    _PIPER_PROC = None
    if piper is not None and piper.returncode is None:
        try:
            piper.stdin.close()
        except Exception:  # noqa: BLE001
            pass
        try:
            await asyncio.wait_for(piper.wait(), 3)
        except Exception:  # noqa: BLE001
            piper.kill()


@app.get("/api/videos")
async def api_videos() -> JSONResponse:
    """The most recent finished renders, so a reload never loses a video."""
    items = []
    for p in sorted(VIDEO_DIR.glob("*.mp4"), key=lambda f: f.stat().st_mtime, reverse=True)[:10]:
        if p.name.startswith("verify_"):
            continue
        items.append({
            "name": p.stem,
            "url": f"/video/{p.name}",
            "kb": p.stat().st_size // 1024,
            "age_s": int(time.time() - p.stat().st_mtime),
        })
    return JSONResponse({"videos": items})


@app.get("/api/video/{job_id}")
async def api_video_status(job_id: str) -> JSONResponse:
    job = VIDEO_JOBS.get(job_id)
    if not job:
        return JSONResponse({"error": "unknown job"}, status_code=404)
    return JSONResponse(job)


@app.get("/video/{name}")
async def api_video_file(name: str) -> FileResponse:
    if not _VIDEO_NAME_RE.fullmatch(name):
        return JSONResponse({"error": "not found"}, status_code=404)
    path = VIDEO_DIR / name
    if not path.is_file():
        return JSONResponse({"error": "not found"}, status_code=404)
    return FileResponse(str(path), media_type="video/mp4")


@app.get("/api/health")
async def health() -> JSONResponse:
    video_active = any(j.get("status") in ("queued", "thinking", "rendering")
                       for j in VIDEO_JOBS.values())
    vname, vprof = video_enhancer()
    vtype = str(vprof.get("type") or vname)
    lipsync = lipsync_architecture() if LIPSYNC_ON else "off"
    # show the profile name when it is specific (gpen-1024), else the type
    vlabel = vname if vname else vtype
    enhancer = str(((CFG.get("lipsync") or {}).get("enhancer") or {}).get("profile") or "-")
    lprovider = ""
    if not video_active and LIPSYNC_ON:
        try:
            async with httpx.AsyncClient(timeout=1.0) as client:
                r = await client.get(f"{LIPSYNC_URL}/health")
                j = r.json()
                lipsync = j.get("profile") or j.get("architecture") or lipsync
                enhancer = j.get("restorer") or j.get("enhancer") or "-"
                lprovider = str(j.get("wav2lip_provider") or "")
        except Exception:  # noqa: BLE001
            lipsync = "offline"
    return JSONResponse({
        "ok": True,
        "build": BUILD,
        "video_active": video_active,
        "video_engine": video_engine()[0],
        "video_enhancer": vlabel,
        "voice": Path(str(PIPER["voice"])).stem,
        "voice_profile": PIPER_NAME,
        "rate": RATE,
        "llm": CFG["llm"]["model"],
        "groq_key": bool(GROQ_KEY),
        "llm_key": bool(LLM_KEY),
        "stt": _active_stt_name(),
        "stt_backend": STT_BACKEND,
        "stt_local_model": Path(WHISPER_ACTIVE_MODEL).stem,
        "stt_local_fallback_model": Path(WHISPER_FALLBACK_MODEL).stem,
        "stt_local_fallback_active": WHISPER_ACTIVE_MODEL != WHISPER_MODEL,
        "stt_prewarm": STT_PREWARM,
        "stt_server_port": WHISPER_SERVER_PORT,
        "stt_server_ready": _WHISPER_SERVER_READY,
        "stt_server_error": _WHISPER_SERVER_ERROR,
        "stt_vad": STT_VAD,
        "stt_vad_model": Path(STT_VAD_MODEL).name if STT_VAD else "",
        "stt_guard": STT_GUARD,
        "vad_silence_ms": int((CFG.get("stt") or {}).get("vad_silence_ms") or 500),
        "lipsync": lipsync,
        "lipsync_provider": lprovider,
        "enhancer": enhancer,
        "captions": bool((CFG.get("ui") or {}).get("captions", False)),
        "video_freeze": bool((CFG.get("ui") or {}).get("video_freeze", False)),
        "crossfade": bool((CFG.get("ui") or {}).get("crossfade", True)),
        "crossfade_duration": max(0, int((CFG.get("ui") or {}).get("crossfade_duration", 750) or 0)),
        "prewarm_mic": bool((CFG.get("ui") or {}).get("prewarm_mic", True)),
        "vision": {"max_side": VISION_MAX_SIDE, "jpeg_quality": VISION_JPEG_QUALITY,
                   "mirror": VISION_MIRROR},
        "progress": progress_modes(),
        "base_box": _base_face_box(),
        "avatar_blur": float((CFG.get("ui") or {}).get("avatar_blur", 0.0) or 0.0),
        "avatar_name": _avatar_name(),
        "android_voice_interrupt": bool((CFG.get("ui") or {}).get("android_voice_interrupt", True)),
        "android_echo_delay_ms": (CFG.get("ui") or {}).get("android_echo_delay_ms", 300),
        "android_echo_warmup_ms": (CFG.get("ui") or {}).get("android_echo_warmup_ms", 600),
        "object_fit": str((CFG.get("ui") or {}).get("object_fit") or "contain"),
    "sadtalker_prewarm": SADTALKER_PREWARM,
    "android_interrupt_margin": float((CFG.get("ui") or {}).get("android_interrupt_margin", 1.35)),
    "android_interrupt_min": float((CFG.get("ui") or {}).get("android_interrupt_min", 0.07)),
    "android_interrupt_sustain_ms": int((CFG.get("ui") or {}).get("android_interrupt_sustain_ms", 150)),
    "android_interrupt_threshold": float((CFG.get("ui") or {}).get("android_interrupt_threshold", 0.14)),
        "latency": latency_summary(),
        "stats": STATS,
        "history": len(CHAT_HISTORY),
    })


@app.post("/api/stt")
async def api_stt(file: UploadFile = File(...)) -> JSONResponse:
    t0 = time.perf_counter()
    data = await file.read()
    try:
        text = await stt_from_bytes(data, file.content_type or "audio/webm",
                                    file.filename or "audio.webm")
    except Exception as exc:  # noqa: BLE001
        STATS["last_error"] = f"stt: {exc}"
        return JSONResponse({"error": str(exc)}, status_code=502)
    STATS["stt_ms"] = int((time.perf_counter() - t0) * 1000)
    return JSONResponse({"text": text, "ms": STATS["stt_ms"]})


@app.post("/api/chat")
async def api_chat(payload: dict) -> JSONResponse:
    text = (payload.get("text") or "").strip()
    if not text:
        return JSONResponse({"error": "empty text"}, status_code=400)
    image_data = None
    if payload.get("image"):
        try:
            image_data = _vision_image(payload.get("image"))[0]
        except Exception as exc:  # noqa: BLE001
            return JSONResponse({"error": f"image: {exc}"}, status_code=400)
    t0 = time.perf_counter()
    pcm = bytearray()
    segments: list[dict] = []
    try:
        async def sink(chunk: bytes) -> None:
            pcm.extend(chunk)

        async def collect(msg: dict) -> None:
            if msg.get("type") == "segment":
                segments.append(msg)

        reply = await run_turn(text, collect, sink, image=image_data, lip_sync=False)
        pcm = bytearray(b"".join(base64.b64decode(s["audio_b64"]) for s in segments))
    except Exception as exc:  # noqa: BLE001
        STATS["last_error"] = f"chat: {exc}"
        return JSONResponse({"error": str(exc)}, status_code=502)
    return JSONResponse({
        "user_text": text,
        "reply": reply,
        "rate": RATE,
        "audio_b64": base64.b64encode(bytes(pcm)).decode("ascii"),
        "ms": int((time.perf_counter() - t0) * 1000),
    })


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket) -> None:
    await ws.accept()
    send_lock = asyncio.Lock()
    state: dict = {
        "turn_id": 0, "task": None,
        "audio": bytearray(), "audio_rate": 16000,
        "audio_active": False, "audio_image": None,
    }

    async def send_json(msg: dict) -> None:
        binary_frames = None
        if msg.get("type") in ("segment", "frames_more") and msg.get("frames"):
            binary_frames = [base64.b64decode(frame) for frame in msg["frames"]]
            msg = dict(msg)
            msg["frames"] = []
            msg["frames_binary"] = len(binary_frames)
        async with send_lock:
            await ws.send_text(json.dumps(msg, ensure_ascii=False))
            if binary_frames:
                meta = json.dumps({"type": msg.get("type"), "id": msg.get("id"),
                                   "turn": msg.get("turn"), "count": len(binary_frames)},
                                  ensure_ascii=False).encode("utf-8")
                payload = bytearray(struct.pack(">I", len(meta)))
                payload.extend(meta)
                for frame in binary_frames:
                    payload.extend(struct.pack(">I", len(frame)))
                    payload.extend(frame)
                await ws.send_bytes(bytes(payload))

    async def send_pcm(chunk: bytes) -> None:
        await send_json({"type": "audio", "rate": RATE,
                         "data": base64.b64encode(chunk).decode("ascii")})

    async def cancel_turn() -> None:
        # invalidate all messages still produced by the previous turn and stop
        # its LLM/TTS/lipsync work; the receive loop stays free while STT runs.
        state["turn_id"] += 1
        task = state["task"]
        state["task"] = None
        if task is not None and not task.done():
            task.cancel()

    async def process_turn(turn_id: int, user_text: str,
                           image: str | None = None) -> None:
        async def send_turn(msg: dict) -> None:
            if turn_id != state["turn_id"]:
                return
            send = dict(msg)
            send["turn"] = turn_id
            await send_json(send)

        try:
            await send_turn({"type": "user_text", "text": user_text})
            async def send_progress(value: int) -> None:
                await send_turn({"type": "progress", "value": value})
            progress_cb = send_progress if progress_modes()["wav2lip"] == "percent" else None
            reply = await run_turn(user_text, send_turn, send_pcm, progress_cb=progress_cb,
                                   image=image)
            await send_turn({"type": "done", "reply": reply, "stats": STATS})
        except asyncio.CancelledError:
            return
        except Exception as exc:  # noqa: BLE001
            STATS["last_error"] = f"turn: {exc}"
            try:
                await send_turn({"type": "error", "message": str(exc)})
            except Exception:  # noqa: BLE001
                pass

    async def process_audio_job(turn_id: int, get_text, image_raw: str | None) -> None:
        try:
            t0 = time.perf_counter()
            user_text = await get_text()
            if turn_id != state["turn_id"]:
                return
            STATS["stt_ms"] = int((time.perf_counter() - t0) * 1000)
            if not user_text:
                await send_json({"type": "done", "reply": "", "empty": True,
                                 "turn": turn_id})
                return
            image = None
            if image_raw:
                try:
                    image = _vision_image(image_raw)[0]
                except Exception as exc:  # noqa: BLE001
                    STATS["last_error"] = f"vision: {exc}"
            await process_turn(turn_id, user_text, image)
        except asyncio.CancelledError:
            return
        except Exception as exc:  # noqa: BLE001
            STATS["last_error"] = f"stt: {exc}"
            if turn_id == state["turn_id"]:
                try:
                    await send_json({"type": "error",
                                     "message": f"Spracherkennung: {exc}",
                                     "turn": turn_id})
                except Exception:  # noqa: BLE001
                    pass

    def launch_audio_job(turn_id: int, get_text, image_raw: str | None) -> None:
        state["task"] = asyncio.create_task(process_audio_job(turn_id, get_text, image_raw))

    try:
        while True:
            raw = await ws.receive_text()
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if not isinstance(msg, dict):
                continue

            kind = msg.get("type")
            if kind == "interrupt":
                await cancel_turn()
                continue

            if kind == "audio_start":
                await cancel_turn()
                try:
                    rate = int(msg.get("rate") or 16000)
                except (TypeError, ValueError):
                    rate = 16000
                state["audio"] = bytearray()
                state["audio_rate"] = max(4000, min(96000, rate))
                state["audio_limit"] = _audio_buffer_limit_bytes(state["audio_rate"])
                state["audio_active"] = True
                state["audio_image"] = None
                asyncio.create_task(prewarm_http_connections())
                continue

            if kind == "audio_chunk":
                if not state["audio_active"]:
                    continue
                try:
                    data = base64.b64decode(msg.get("data") or "", validate=True)
                except Exception as exc:  # noqa: BLE001
                    state["audio"] = bytearray()
                    state["audio_active"] = False
                    STATS["last_error"] = f"ws audio chunk: {exc}"
                    await send_json({"type": "error", "message": "Ungültige Audiodaten",
                                     "turn": state["turn_id"]})
                    continue
                if len(state["audio"]) + len(data) > state.get("audio_limit", _audio_buffer_limit_bytes(16000)):
                    state["audio"] = bytearray()
                    state["audio_active"] = False
                    STATS["last_error"] = "ws audio buffer limit exceeded"
                    await send_json({"type": "error",
                                     "message": f"Aufnahme zu lang (maximal {AUDIO_BUFFER_MAX_SECONDS} Sekunden).",
                                     "turn": state["turn_id"]})
                    continue
                state["audio"].extend(data)
                continue

            if kind == "audio_cancel":
                state["audio"] = bytearray()
                state["audio_active"] = False
                state["audio_image"] = None
                continue

            if kind == "audio_end":
                if not state["audio_active"]:
                    continue
                state["audio_active"] = False
                pcm = bytes(state["audio"])
                state["audio"] = bytearray()
                rate = state["audio_rate"]
                image_raw = msg.get("image") or state.get("audio_image")
                state["audio_image"] = None
                if not pcm:
                    await send_json({"type": "done", "reply": "", "empty": True,
                                     "turn": state["turn_id"]})
                    continue
                turn_id = state["turn_id"]
                wav = _wav_bytes_from_pcm16(pcm, rate)

                async def get_wav_text(wav=wav):
                    return await stt_from_bytes(wav, "audio/wav", "mic.wav")

                launch_audio_job(turn_id, get_wav_text, image_raw)
                continue

            if kind == "text":
                user_text = msg.get("text").strip() if isinstance(msg.get("text"), str) else ""
                if not user_text:
                    await send_json({"type": "done", "reply": "", "empty": True,
                                     "turn": state["turn_id"]})
                    continue
                image_data = None
                if msg.get("image"):
                    try:
                        image_data = _vision_image(msg.get("image"))[0]
                    except Exception as exc:  # noqa: BLE001
                        STATS["last_error"] = f"vision: {exc}"
                await cancel_turn()
                turn_id = state["turn_id"]
                state["task"] = asyncio.create_task(process_turn(turn_id, user_text, image_data))
                continue

            if kind == "audio":
                # Legacy one-blob message. Decode here, transcribe in a task so an
                # interrupt still reaches the receive loop immediately.
                await cancel_turn()
                try:
                    data = base64.b64decode(msg.get("data") or "", validate=True)
                except Exception as exc:  # noqa: BLE001
                    STATS["last_error"] = f"ws audio data: {exc}"
                    await send_json({"type": "error", "message": "Ungültige Audiodaten",
                                     "turn": state["turn_id"]})
                    continue
                mime = str(msg.get("mime") or "audio/webm")
                filename = str(msg.get("filename") or "audio.webm")
                image_raw = msg.get("image")
                turn_id = state["turn_id"]

                async def get_blob_text(data=data, mime=mime, filename=filename):
                    return await stt_from_bytes(data, mime, filename)

                launch_audio_job(turn_id, get_blob_text, image_raw)
                continue
    except WebSocketDisconnect:
        pass
    except Exception as exc:  # noqa: BLE001
        STATS["last_error"] = f"ws: {exc}"
        try:
            await ws.close()
        except Exception:  # noqa: BLE001
            pass
    finally:
        await cancel_turn()
        state["audio"] = bytearray()
        state["audio_active"] = False


if __name__ == "__main__":

    import uvicorn

    srv = CFG["server"]
    host = srv["host"]
    log_level = srv.get("log_level", "info")

    configs = [uvicorn.Config(app, host=host, port=int(srv["port"]), log_level=log_level)]
    tls = (CFG.get("server") or {}).get("tls") or CFG.get("tls") or {}
    if tls.get("enabled"):
        configs.append(uvicorn.Config(
            app, host=host, port=int(tls["port"]), log_level=log_level,
            ssl_certfile=str(resolve_path(tls["cert"])),
            ssl_keyfile=str(resolve_path(tls["key"])),
        ))

    async def serve_all() -> None:
        await asyncio.gather(*[uvicorn.Server(c).serve() for c in configs])

    asyncio.run(serve_all())
