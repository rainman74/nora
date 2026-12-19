import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
import app

configured_max = int(
    ((app.CFG.get("llm") or {}).get("history") or {}).get("max_context_tokens") or 64000
)
assert app.HISTORY_MAX_TOKENS == configured_max, (app.HISTORY_MAX_TOKENS, configured_max)
assert app.HISTORY_RECENT_TURNS > 12, app.HISTORY_RECENT_TURNS
assert app.HISTORY_STORE_TURNS >= app.HISTORY_RECENT_TURNS

saved = (app.CHAT_HISTORY, app.HISTORY_STORE_TURNS, app.HISTORY_RECENT_TURNS,
         app.HISTORY_MAX_TOKENS)
try:
    app.CHAT_HISTORY = []
    app.HISTORY_STORE_TURNS = 200
    app.HISTORY_RECENT_TURNS = 20
    app.HISTORY_MAX_TOKENS = configured_max
    for i in range(35):
        app._remember_turn(f"Frage {i}", f"Antwort {i}")
    assert len(app.CHAT_HISTORY) == 70, len(app.CHAT_HISTORY)
    msgs = app.llm_messages("aktuelle Frage")
    history = msgs[1:-1]
    assert len(history) == 40, len(history)
    assert history[0]["content"] == "Frage 15", history[0]
    assert history[-1]["content"] == "Antwort 34", history[-1]

    # Storage limit vs prompt window are independent; the newest pairs stay complete.
    app.CHAT_HISTORY = []
    app.HISTORY_STORE_TURNS = 10
    app.HISTORY_RECENT_TURNS = 50
    app.HISTORY_MAX_TOKENS = configured_max
    for i in range(15):
        app._remember_turn(f"q{i}", f"a{i}")
    assert len(app.CHAT_HISTORY) == 20, len(app.CHAT_HISTORY)
    assert app.CHAT_HISTORY[0]["content"] == "q5"
    assert len(app.llm_messages("now")[1:-1]) == 20

    # A small character budget trims older complete pairs, keeping the newest.
    app.CHAT_HISTORY = []
    app.HISTORY_STORE_TURNS = 100
    app.HISTORY_RECENT_TURNS = 50
    app.HISTORY_MAX_TOKENS = 320
    for i in range(10):
        app._remember_turn(f"question-{i}-" + "x" * 30, f"answer-{i}-" + "y" * 30)
    history = app.llm_messages("now")[1:-1]
    assert len(history) >= 2 and len(history) % 2 == 0, len(history)
    assert history[0]["role"] == "user" and history[-1]["role"] == "assistant"
    assert history[-2]["content"].startswith("question-9-"), history[-2]
    assert history[-1]["content"].startswith("answer-9-"), history[-1]

finally:
    (app.CHAT_HISTORY, app.HISTORY_STORE_TURNS, app.HISTORY_RECENT_TURNS,
     app.HISTORY_MAX_TOKENS) = saved

print("conversation memory beyond 12 answers and budget trimming pass")
