import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
import app

model = Path(app.WHISPER_MODEL)
fallback = Path(app.WHISPER_FALLBACK_MODEL)
full = ROOT / "models" / "whisper" / "whisper-large-v3-turbo"
q5 = ROOT / "models" / "whisper" / "ggml-large-v3-turbo-q5_0.bin"
assert model.name == q5.name and fallback.name == q5.name
assert model.is_file() and fallback.is_file() and full.is_file()
assert Path(app.STT_VAD_MODEL).is_file()
assert app._whisper_model_candidates() == [str(model)]
assert app.STT_WHISPER_THREADS == 12
assert app.STT_WHISPER_GPU is True
models = (ROOT / "models" / "whisper")
files = {p.name for p in models.iterdir() if p.is_file()}
assert files == {
    "whisper-large-v3-turbo",
    "ggml-large-v3-turbo-q5_0.bin",
    "ggml-silero-v6.2.0.bin",
}, files
print("Whisper q5 CUDA default + full-model availability + VAD selection passes")
