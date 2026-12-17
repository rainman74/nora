#!/usr/bin/env python3
"""Idempotent Nora model loader + TensorRT cache builder.

The model manifest lives beside this file in ``model_sources.json``.  Existing
files/archives are kept; a missing file is downloaded atomically via a .part
file.  The script never deletes or truncates an existing model.  Run it with the
Nora venv (the cmd/ps1 wrappers do that for you).

    python scripts/install_models.py                 # download + build TRT
    python scripts/install_models.py --download-only
    python scripts/install_models.py --trt-only
    python scripts/install_models.py --dry-run
"""

from __future__ import annotations

import argparse
import gc
import json
import os
import shutil
import sys
import tempfile
import time
import types
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SC = ROOT / "scripts"
MODELS = ROOT / "models"
MANIFEST = SC / "model_sources.json"
sys.path.insert(0, str(SC))


def _mb(n: int) -> str:
    return f"{n / 1024**2:.1f} MB"


def _get(client, url: str):
    return client.stream("GET", url)


def _download_file(client, url: str, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    try:
        print(f"  loading {target.relative_to(ROOT).as_posix()} ...", flush=True)
        with client.stream("GET", url) as r:
            r.raise_for_status()
            total = int(r.headers.get("content-length") or 0)
            done = 0
            with part.open("wb") as fh:
                for chunk in r.iter_bytes(1024 * 1024):
                    fh.write(chunk)
                    done += len(chunk)
                    if total and (done == total or done // (128 * 1024**2) != (done - len(chunk)) // (128 * 1024**2)):
                        print(f"    {done / total * 100:5.1f}%  {_mb(done)} / {_mb(total)}", flush=True)
        if part.stat().st_size == 0:
            raise RuntimeError("empty file downloaded")
        os.replace(part, target)
        print(f"  done {_mb(target.stat().st_size)}", flush=True)
    finally:
        try:
            part.unlink()
        except FileNotFoundError:
            pass


def download_files(dry_run: bool = False) -> None:
    import httpx

    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    timeout = httpx.Timeout(connect=30, read=300, write=30, pool=30)
    with httpx.Client(timeout=timeout, follow_redirects=True, headers={"User-Agent": "Nora-model-installer/1"}) as client:
        for entry in manifest.get("files", []):
            target = MODELS / entry["path"]
            if target.is_file() and target.stat().st_size > 0:
                continue
            rel = target.relative_to(ROOT).as_posix()
            if dry_run:
                print(f"MISSING {rel}")
                continue
            print(f"[File] {rel}", flush=True)
            try:
                _download_file(client, entry["url"], target)
            except Exception as exc:  # noqa: BLE001
                raise RuntimeError(f"Download failed: {rel} ({entry['url']}): {exc}") from exc


def _extract_zip(zip_path: Path, target: Path, sentinel: str, exclude: list[str] | None = None) -> None:
    if (target / sentinel).is_file():
        return
    with tempfile.TemporaryDirectory(prefix="nora-src-", dir=str(MODELS)) as td:
        temp = Path(td)
        with zipfile.ZipFile(zip_path) as zf:
            zf.extractall(temp)
        tops = [p for p in temp.iterdir() if p.is_dir()]
        source = tops[0] if len(tops) == 1 else temp
        for rel in (exclude or []):
            victim = source / rel
            if victim.is_dir():
                shutil.rmtree(victim)
            elif victim.exists():
                victim.unlink()
        target.mkdir(parents=True, exist_ok=True)
        for item in source.iterdir():
            dst = target / item.name
            if item.is_dir():
                shutil.copytree(item, dst, dirs_exist_ok=True)
            else:
                shutil.copy2(item, dst)
    if not (target / sentinel).is_file():
        raise RuntimeError(f"Archive without sentinel {sentinel}: {target}")


def download_archives(dry_run: bool = False) -> None:
    import httpx

    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    if not dry_run:
        (ROOT / "logs").mkdir(parents=True, exist_ok=True)
    timeout = httpx.Timeout(connect=30, read=300, write=30, pool=30)
    with httpx.Client(timeout=timeout, follow_redirects=True, headers={"User-Agent": "Nora-model-installer/1"}) as client:
        for entry in manifest.get("archives", []):
            target = MODELS / entry["path"]
            sentinel = entry["sentinel"]
            if (target / sentinel).is_file():
                continue
            if dry_run:
                print(f"MISSING archive {entry['path']} (Sentinel {sentinel})")
                continue
            print(f"[Archive] {entry['path']} <- {entry['url']}", flush=True)
            with tempfile.TemporaryDirectory(prefix="nora-zip-", dir=str(ROOT / "logs")) as td:
                zip_path = Path(td) / "source.zip"
                with client.stream("GET", entry["url"]) as r:
                    r.raise_for_status()
                    with zip_path.open("wb") as fh:
                        for chunk in r.iter_bytes(1024 * 1024):
                            fh.write(chunk)
                _extract_zip(zip_path, target, sentinel, entry.get("exclude"))
            print(f"  ok {entry['path']}", flush=True)


def download_gdown(dry_run: bool = False) -> None:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    for entry in manifest.get("gdown_folders", []):
        dest = MODELS / entry["path"]
        expected = dest / entry["expected"]
        if expected.is_file() and expected.stat().st_size > 0:
            continue
        if dry_run:
            print(f"MISSING Google Drive {entry['expected']}")
            continue
        import gdown

        print(f"[Google Drive] {entry['path']} ...", flush=True)
        dest.mkdir(parents=True, exist_ok=True)
        gdown.download_folder(url=entry["url"], output=str(dest), quiet=False, use_cookies=False)
        found = next((p for p in dest.rglob(entry["expected"]) if p.is_file()), None)
        if not found:
            raise RuntimeError(f"Google Drive download without {entry['expected']}: {entry['url']}")
        if found != expected:
            shutil.move(str(found), str(expected))
        print(f"  ok {expected.relative_to(ROOT).as_posix()} ({_mb(expected.stat().st_size)})", flush=True)


def ensure_generated(dry_run: bool = False) -> None:
    """Create local derived artifacts when their source weights exist."""
    hdtr = MODELS / "hdtr"
    pth = hdtr / "lip-clarity-model.pth"
    onnx = hdtr / "lip-clarity-model.onnx"
    if not onnx.is_file() and pth.is_file():
        if dry_run:
            print("MISSING generated hdtr/lip-clarity-model.onnx")
        else:
            print("[HDTR] exporting lip-clarity-model.onnx from .pth ...", flush=True)
            import torch

            sys.path.insert(0, str(ROOT / "server"))
            from hdtr_model import Generator

            opt = types.SimpleNamespace(mask_channel=6, ref_channel=3, mouth_size=96,
                                        test_batch_size=8, test_workers=0)
            model = Generator(opt)
            ckpt = torch.load(str(pth), map_location="cpu", weights_only=False)
            state = ckpt.get("state_dict", ckpt)
            state = {k.replace("module.", ""): v for k, v in state.items()}
            model.load_state_dict(state)
            model.eval()
            dummy = tuple(torch.zeros(1, 3, 96, 96) for _ in range(3))
            with torch.no_grad():
                torch.onnx.export(model, dummy, str(onnx), opset_version=17,
                                  input_names=["mask", "mean_mask", "image"],
                                  output_names=["out"], do_constant_folding=True)
            print(f"  ok {_mb(onnx.stat().st_size)}", flush=True)
            del model, ckpt, state
            gc.collect()

    lm = hdtr / "landmarks.json"
    if not lm.is_file() and onnx.is_file():
        if dry_run:
            print("MISSING generated hdtr/landmarks.json")
        else:
            print("[HDTR] computing landmarks.json ...", flush=True)
            # lipsync_worker imports its model helpers at module level, but does
            # not load models until main(); _hdtr_asset_lms only uses assets.
            import subprocess

            code = ("import sys; sys.path.insert(0, 'server'); "
                    "import lipsync_worker as w; w._hdtr_asset_lms(); print('landmarks ok')")
            venv_py = ROOT / "venv" / "Scripts" / "python.exe"
            subprocess.run([str(venv_py) if venv_py.is_file() else sys.executable, "-c", code], cwd=ROOT, check=True)


def _providers(cache_dir: Path, fp16: bool) -> list:
    return [("TensorrtExecutionProvider", {
        "trt_fp16_enable": bool(fp16),
        "trt_engine_cache_enable": True,
        "trt_engine_cache_path": str(cache_dir),
        "trt_timing_cache_enable": True,
    }), "CUDAExecutionProvider", "CPUExecutionProvider"]


def _feed_for(session):
    import numpy as np

    feed = {}
    for inp in session.get_inputs():
        typ = str(inp.type)
        dtype = np.float16 if "float16" in typ else (np.float64 if "double" in typ else np.float32)
        if inp.name == "w":
            feed[inp.name] = np.asarray(0.9, dtype=dtype)
            continue
        shape = []
        for i, d in enumerate(inp.shape):
            if isinstance(d, int) and d > 0:
                shape.append(d)
            elif i == 0:
                shape.append(1)
            elif i in (2, 3):
                shape.append(512)
            else:
                shape.append(1)
        feed[inp.name] = np.zeros(shape, dtype=dtype)
    return feed


def build_trt() -> None:
    """Run each configured TRT path once so onnxruntime fills its cache."""
    import numpy as np
    import onnxruntime as ort

    from nora_paths import enable_tensorrt, resolve

    if not enable_tensorrt():
        raise RuntimeError("enable_tensorrt() failed")
    cfg = json.loads((ROOT / "config" / "nora.json").read_text(encoding="utf-8"))
    trt_cache = MODELS / "trt" / "cache"
    trt_cache.mkdir(parents=True, exist_ok=True)

    def session(path: Path, cache_name: str, fp16: bool):
        if not path.is_file():
            raise RuntimeError(f"Model missing: {path}")
        cache_dir = trt_cache / (cache_name if fp16 else cache_name + "_fp32")
        cache_dir.mkdir(parents=True, exist_ok=True)
        print(f"[TRT] {path.relative_to(ROOT).as_posix()} -> {cache_dir.relative_to(ROOT).as_posix()} (fp16={fp16})", flush=True)
        sess = ort.InferenceSession(str(path), providers=_providers(cache_dir, fp16))
        if "TensorrtExecutionProvider" not in sess.get_providers():
            raise RuntimeError(f"TensorRT not active for {path}: {sess.get_providers()}")
        return sess

    def run_image(path: Path, cache_name: str, fp16: bool):
        sess = session(path, cache_name, fp16)
        sess.run(None, _feed_for(sess))
        print(f"  ok  providers={sess.get_providers()[0]}  engines={len(list((trt_cache / (cache_name if fp16 else cache_name + '_fp32')).glob('*.engine')))}", flush=True)
        del sess
        gc.collect()

    def run_wav2lip(path: Path, size: int, a_alpha: float | None = None):
        if not path.is_file():
            raise RuntimeError(f"Wav2Lip model missing: {path}")
        cache_name = "wav2lip256" if size == 256 else "wav2lip96"
        if size == 256 and a_alpha is not None:
            # Follow the worker: use a patched ONNX variant only when the
            # baked alpha constant differs from the configured a_alpha.
            try:
                import onnx
                from onnx import numpy_helper

                m = onnx.load(str(path))
                baked = None
                for n in m.graph.node:
                    if n.op_type == "Constant" and n.attribute and n.attribute[0].name == "value":
                        t = numpy_helper.to_array(n.attribute[0].t)
                        if t.size == 1:
                            baked = float(t.flatten()[0])
                            break
                if baked is not None and abs(baked - a_alpha) > 0.001:
                    variant = path.with_name(path.stem + f"_a{a_alpha:g}.onnx")
                    if not variant.is_file():
                        print(f"[TRT] Wav2Lip256 a_alpha {baked:g} -> {a_alpha:g}", flush=True)
                        for n in m.graph.node:
                            if n.op_type == "Constant" and n.attribute and n.attribute[0].name == "value":
                                t = numpy_helper.to_array(n.attribute[0].t)
                                if t.size == 1:
                                    n.attribute[0].t.CopyFrom(numpy_helper.from_array(np.array(a_alpha, dtype=np.float32)))
                                    break
                        onnx.save(m, str(variant))
                    path = variant
                    cache_name = f"wav2lip256_a{a_alpha:g}"
            except Exception as exc:  # noqa: BLE001
                print(f"[TRT] Alpha check/warmup not possible: {exc}", flush=True)
        batch = 8 if size == 256 else 64
        sess = session(path, cache_name, True)
        sess.run(None, {
            "audio": np.zeros((batch, 1, 80, 16), dtype=np.float32),
            "face": np.zeros((batch, 6, size, size), dtype=np.float32),
        })
        print(f"  ok  Wav2Lip-{size} batch={batch} engines={len(list((trt_cache / cache_name).glob('*.engine')))}", flush=True)
        del sess
        gc.collect()

    lipsync = cfg.get("lipsync") or {}
    for name, prof in (lipsync.get("profiles") or {}).items():
        arch = str(prof.get("architecture") or lipsync.get("architecture") or "wav2lip").lower()
        size = 256 if arch.startswith("wav2lip256") else 96
        model = prof.get("model") or prof.get("onnx") or lipsync.get("model") or lipsync.get("onnx")
        if not model:
            print(f"[TRT] skipping {name}: no model path", flush=True)
            continue
        run_wav2lip(resolve(model), size, float(prof.get("a_alpha", 2.0)) if size == 256 else None)

    enh = lipsync.get("enhancer") or {}
    profiles = enh.get("profiles") or {}

    def add_profile(name: str, prof: dict) -> None:
        typ = str(prof.get("type") or name).lower()
        if typ == "hybrid":
            for stage in ("stage1", "stage2"):
                s = prof.get(stage) or {}
                if not s:
                    continue
                s2 = dict(s)
                if stage == "stage2" and "type" not in s2:
                    s2["type"] = "gfpgan-rt"
                if stage == "stage1" and "type" not in s2:
                    s2["type"] = "gpen-rt"
                add_profile(name + "." + stage, s2)
            return
        teeth = prof.get("teeth_restore") if isinstance(prof.get("teeth_restore"), dict) else None
        if teeth and str(teeth.get("type") or "").lower() == "hdtr":
            tmodel = teeth.get("model") or "../models/hdtr/lip-clarity-model.onnx"
            tpath = resolve(tmodel)
            if tpath.suffix.lower() != ".onnx":
                tpath = tpath.with_suffix(".onnx")
            run_image(tpath, "hdtr", bool(teeth.get("trt_fp16", True)))
        if typ in ("none", "gfpgan", "hdtr"):
            return
        if (typ.startswith("gpen") or typ.startswith("gfpgan-rt")
                or typ.startswith("restoreformer") or typ.startswith("codeformer")):
            model = prof.get("model")
            if not model:
                print(f"[TRT] skipping {name}: no model path", flush=True)
                return
            run_image(resolve(model), "gpen", bool(prof.get("trt_fp16", True)))

    for pname, prof in profiles.items():
        add_profile(pname, prof)

    # Keep the existing FP32 HDTR cache complete as well.  It is not used by
    # the currently active profile, but belongs to the delivered cache set.
    hdtr_path = MODELS / "hdtr" / "lip-clarity-model.onnx"
    if hdtr_path.is_file() and not any((trt_cache / "hdtr_fp32").glob("*.engine")):
        run_image(hdtr_path, "hdtr", False)

    all_engine = sorted(p.relative_to(MODELS).as_posix() for p in trt_cache.rglob("*.engine"))
    print(f"[TRT] Cache ready: {len(all_engine)} engine files under models/trt/cache", flush=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--download-only", action="store_true")
    ap.add_argument("--trt-only", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    if not a.trt_only:
        download_files(a.dry_run)
        download_archives(a.dry_run)
        download_gdown(a.dry_run)
        ensure_generated(a.dry_run)
    if not a.download_only and not a.dry_run:
        t0 = time.time()
        build_trt()
        print(f"[TRT] finished in {time.time()-t0:.1f}s", flush=True)
    print("Model installation complete.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
