import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
import app

main = Path(app.WHISPER_MODEL)
fallback = Path(app.WHISPER_FALLBACK_MODEL)
assert main.name == "whisper-large-v3-turbo", main
assert fallback.name == "ggml-large-v3-turbo-q5_0.bin", fallback
assert main.is_file() and fallback.is_file()
assert Path(app.STT_VAD_MODEL).is_file()
assert app._whisper_model_candidates() == [str(main), str(fallback)]
models = (ROOT / "models" / "whisper")
files = {p.name for p in models.iterdir() if p.is_file()}
assert files == {
    "whisper-large-v3-turbo",
    "ggml-large-v3-turbo-q5_0.bin",
    "ggml-silero-v6.2.0.bin",
}, files
print("Whisper main + q5_0 fallback + VAD selection passes")
