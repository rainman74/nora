import os
import sys
import time
from pathlib import Path

import imageio_ffmpeg
import numpy as np
import soundfile as sf
import soxr

from avtr1_renderer.pipeline import Pipeline
from avtr1_renderer.types import Chunk, RenderOptions

SAMPLE_RATE = 16_000
FPS = 25
ROOT = Path(__file__).resolve().parents[1]
if os.environ.get('AVTR1_TEST_AUDIO'):
    AUDIO = Path(os.environ['AVTR1_TEST_AUDIO'])
else:
    candidates = sorted((ROOT / 'example').glob('speaker_*'))
    AUDIO = candidates[0] if candidates else (ROOT / 'example' / 'speaker_1.ogg')


def load_mono_16k(path: Path) -> np.ndarray:
    audio, sr = sf.read(str(path), dtype='float32', always_2d=True)
    audio = audio.mean(axis=1)
    if sr != SAMPLE_RATE:
        audio = soxr.resample(audio, sr, SAMPLE_RATE, quality='HQ')
    return audio.astype(np.float32)


def fit_duration(audio: np.ndarray, n: int) -> np.ndarray:
    if audio.shape[0] == n:
        return audio
    if audio.shape[0] > n:
        return audio[:n]
    return np.concatenate([audio, np.zeros(n - audio.shape[0], dtype=audio.dtype)])


def align_tracks(speech):
    n = speech.shape[0]
    return fit_duration(speech, n), np.zeros(n, dtype=np.float32)


def chunk_window(pipeline):
    mg = pipeline._motion_generator
    return (mg.chunk_size + mg.future_size) * mg.frame_len + mg.audio_shift


def chunk_step(pipeline):
    mg = pipeline._motion_generator
    return mg.chunk_size * mg.frame_len


def slice_chunks(audio, window, step):
    n_steps = max(1, (len(audio) + step - 1) // step)
    chunks = []
    for i in range(n_steps):
        start = i * step
        piece = audio[start:start + window]
        if len(piece) < window:
            piece = np.pad(piece, (0, window - len(piece)))
        chunks.append(piece)
    return chunks


def render(pipeline, avatar, out_path: Path) -> dict:
    speech = load_mono_16k(AUDIO)
    speech, listen = align_tracks(speech)
    window = chunk_window(pipeline)
    step = chunk_step(pipeline)
    speech_chunks = slice_chunks(speech, window, step)
    listen_chunks = slice_chunks(listen, window, step)
    out_h, out_w = avatar.source.shape[-2:]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    writer = imageio_ffmpeg.write_frames(
        str(out_path), size=(out_w, out_h), fps=FPS, codec='libx264',
        pix_fmt_in='yuv420p', pix_fmt_out='yuv420p', quality=8,
        macro_block_size=1, audio_path=str(AUDIO), audio_codec='aac')
    writer.send(None)
    options = RenderOptions(pixel_format='yuv_i420', bg_id='plain_white', stream_frames=True)
    state = None
    produced = 0
    chunk_times = []
    try:
        for sp, ls in zip(speech_chunks, listen_chunks):
            c0 = time.perf_counter()
            state, frames_iter = pipeline.process_chunk(avatar, Chunk(audio_speech=sp, audio_listen=ls), state, options)
            for frame in frames_iter:
                writer.send(frame.data.tobytes())
                produced += 1
            chunk_times.append((time.perf_counter() - c0) * 1000)
    finally:
        writer.close()
    return {'frames': produced, 'seconds': round(produced / FPS, 1),
            'render_s': round(time.perf_counter() - t0, 2),
            'avg_chunk_ms': round(sum(chunk_times) / len(chunk_times), 1),
            'out': str(out_path)}


def main():
    t0 = time.perf_counter()
    storage = Path(os.environ.get('AVTR1_LOCAL_STORAGE', str(ROOT / 'artifacts')))
    storage_root = storage if (storage / 'avatars_artifacts').is_dir() else storage / 'main'
    ref_frames = storage_root / 'avatars_artifacts' / 'reference_frames'
    avatar_ids = ['maria'] + (['nora'] if (ref_frames / 'nora.png').is_file() else [])
    pipeline, registry = Pipeline.from_artifacts(avatar_ids=avatar_ids)
    load_s = time.perf_counter() - t0
    print(f'LOAD_S={load_s:.2f} avatars={sorted(registry)}', flush=True)
    outdir = Path(os.environ.get('AVTR1_TEST_OUT_DIR', str(ROOT / 'tests' / '.tmp')))
    outdir.mkdir(parents=True, exist_ok=True)
    jobs = [
        ('maria', outdir / 'avtr1_maria_warm1.mp4'),
        ('maria', outdir / 'avtr1_maria_warm2.mp4'),
    ]
    if 'nora' in registry:
        jobs.append(('nora', outdir / 'avtr1_nora_custom.mp4'))
    for i, (name, out) in enumerate(jobs, 1):
        if name not in registry:
            print(f'JOB{i} avatar={name} MISSING', flush=True)
            continue
        try:
            result = render(pipeline, registry[name], out)
            print(f'JOB{i} avatar={name} {result}', flush=True)
        except Exception as exc:
            print(f'JOB{i} avatar={name} ERROR {type(exc).__name__}: {exc}', flush=True)
            raise
    print(f'TOTAL_S={time.perf_counter() - t0:.2f}', flush=True)


if __name__ == '__main__':
    main()
