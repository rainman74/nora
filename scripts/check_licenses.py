#!/usr/bin/env python3
"""Check that every Git-tracked Nora file has a documented licence mapping.

This is a routing/coverage check, not legal advice. Use ``--strict`` to fail on
components whose upstream terms are documented but not formally licensed.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
L = "licenses/"
PROJECT_EXACT = {
    ".gitignore", ".gitattributes", "README.md", "CLAUDE.md",
    "start_all.cmd.lnk", "stop_all.cmd.lnk",
    "LICENSE", "COMMERCIAL-LICENSE.md",
}
PROJECT_PREFIXES = ("assets/", "certs/", "config/", "scripts/", "web/")
PROJECT_SERVER = {"server/app.py", "server/latentsync_worker.py", "server/sadtalker_worker.py", "server/lipsync_worker.py"}
WHISPER_CUDA = {
    "cublas64_12.dll", "cublaslt64_12.dll", "cudart64_12.dll",
    "nvrtc64_120_0.dll", "nvrtc-builtins64_124.dll",
}


def classify(path: str):
    """Return (label, evidence, status) or None for an unknown path."""
    if path.startswith(L):
        return ("License texts and mapping", L + "README.md", "ok")
    # Vendored / adapted code first.
    if path.startswith("server/wav2lip_src/"):
        return ("Wav2Lip (non-commercial only)", L + "upstream/Rudrabha-Wav2Lip/README.md", "ok")
    if path == "server/wav2lip256.py":
        return ("metahuman-stream Apache-2.0", L + "upstream/lipku-metahuman-stream/LICENSE", "ok")
    if path == "server/hdtr_model.py":
        return ("HDTR-Net (no license found - All Rights Reserved)", L + "upstream/yylgoodlucky-HDTR-Net/ALL-RIGHTS-RESERVED.md", "review")
    if path.startswith("server/whisper/"):
        name = path.rsplit("/", 1)[-1].lower()
        if name == ".gitignore":
            return ("Nora project-owned (PolyForm Noncommercial 1.0.0)", "LICENSE", "project")
        if name in WHISPER_CUDA:
            return ("NVIDIA CUDA Toolkit 12.4 EULA", L + "upstream/NVIDIA-CUDA-12.4/EULA.txt", "ok")
        return ("whisper.cpp / ggml MIT", L + "upstream/ggml-org-whisper.cpp/LICENSE", "ok")
    if path.startswith("models/codeformer/"):
        return ("CodeFormer S-Lab License 1.0 (non-commercial)", L + "upstream/sczhou-CodeFormer/LICENSE", "ok")
    if path.startswith("models/gfpgan/weights/"):
        return ("GFPGAN/facexlib (MIT)", L + "upstream/xinntao-facexlib/LICENSE", "ok")
    if path.startswith("models/gfpgan/"):
        return ("GFPGAN Apache-2.0", L + "upstream/TencentARC-GFPGAN/LICENSE", "ok")
    if path.startswith("models/gpen/"):
        return ("GPEN (academic/non-commercial; license notice on file)", L + "upstream/yangxy-GPEN/LICENSE-GPEN.txt", "ok")
    if path.startswith("models/hdtr/"):
        return ("HDTR-Net (no license found - All Rights Reserved)", L + "upstream/yylgoodlucky-HDTR-Net/ALL-RIGHTS-RESERVED.md", "review")
    if path.startswith("models/restoreformer/"):
        return ("RestoreFormer Apache-2.0", L + "upstream/wzhouxiff-RestoreFormer/LICENSE", "ok")
    if path.startswith("models/torch/"):
        return ("face_alignment BSD-3-Clause", L + "upstream/1adrianb-face-alignment/LICENSE", "ok")
    if path.startswith("models/trt/"):
        return ("TensorRT SLA (proprietary) + model licenses", L + "python/tensorrt_cu13_libs/LICENSE.txt", "ok")
    if path.startswith("models/voices/"):
        return ("Piper voices MIT + voice cards", L + "upstream/rhasspy-piper-voices/README.md", "ok")
    if path.startswith("models/wav2lip/"):
        return ("Wav2Lip (non-commercial only)", L + "upstream/Rudrabha-Wav2Lip/README.md", "ok")
    # Project-owned files.
    if path in PROJECT_EXACT or path in PROJECT_SERVER or path.startswith(PROJECT_PREFIXES):
        return ("Nora project-owned (PolyForm Noncommercial 1.0.0)", "LICENSE", "project")
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--strict", action="store_true", help="fail on components with merely documented open terms")
    a = ap.parse_args()
    cmd = ["git.exe", "-c", "safe.directory=" + ROOT.as_posix(), "ls-files", "-z"]
    raw = subprocess.check_output(cmd, cwd=ROOT)
    tracked = sorted(x.decode("utf-8", "replace") for x in raw.split(b"\0") if x)
    counts = {"ok": 0, "project": 0, "review": 0, "unclassified": 0}
    review = {}
    unclassified = []
    missing_evidence = {}
    for p in tracked:
        c = classify(p)
        if not c:
            counts["unclassified"] += 1
            unclassified.append(p)
            continue
        label, evidence, status = c
        counts[status] += 1
        if status == "review":
            review.setdefault((label, evidence), []).append(p)
        if evidence:
            if not (ROOT / evidence).is_file():
                missing_evidence.setdefault(evidence, []).append(p)
    print(f"Tracked files: {len(tracked)}")
    print(f"  documented licence: {counts['ok']}")
    print(f"  project-owned:      {counts['project']}")
    print(f"  review/no formal:   {counts['review']}")
    print(f"  unclassified:       {counts['unclassified']}")
    if review:
        print("Review (documented, but not a formal licence file):")
        for (label, evidence), paths in sorted(review.items()):
            print(f"  - {label}: {len(paths)} file(s), e.g. {paths[0]}")
            print(f"    Evidence: {evidence}")
    if missing_evidence:
        print("Missing license evidence:")
        for evidence, paths in sorted(missing_evidence.items()):
            print(f"  - {evidence} (for {len(paths)} file(s))")
    if unclassified:
        print("Unclassified files:")
        for p in unclassified[:100]:
            print("  -", p)
        if len(unclassified) > 100:
            print(f"  ... and {len(unclassified) - 100} more")
    if a.strict and (counts["review"] or counts["unclassified"] or missing_evidence):
        print("STRICT: unresolved license or mapping cases present.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
