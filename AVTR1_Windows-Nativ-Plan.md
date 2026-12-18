# AVTR-1 Windows-Nativ-Plan (x64)

**Status:** Planung – noch keine Windows-Migration umgesetzt. Die laufende, validierte AVTR-1-Variante bleibt bis zur Abnahme WSL2.

**Ziel:** AVTR-1 auf **Windows x64 nativ** betreiben, mit einem eigenen Python-venv und ohne WSL2/Ubuntu/Pixi zur Laufzeit. Nora spricht die Bridge weiterhin über HTTP auf Port 8798 an; der Video-Modus und die AVTR-1-Konfiguration bleiben aus Sicht des Nutzers AVTR-1.

**Nicht-Ziele dieses Schritts:**

- keine Änderung am AVTR-1-Streaming-/WebRTC-Demo (`avaturn_live_streamer` wird von Nora nicht gebraucht),
- kein Windows-ARM,
- kein Umbau des bestehenden Nora-Haupt-venv (`venv`),
- noch kein Entfernen des WSL2-Fallbacks aus Nora.

---

## 1. Repository-Strategie

### Basis

- Unsere angepasste Basis: **<https://github.com/rainman74/avtr-1-custom>** (`main`).
- Der lokale AVTR-1-Checkout unter `server\avtr-1` steht auf Commit `eb1e5a8` und entspricht damit dem aktuellen Stand von `avtr-1-custom`.
- Neues Zuhause der Windows-Migration: **<https://github.com/rainman74/avtr-1-win>**.

### Rolle der Repositories

| Repository | Aufgabe |
|---|---|
| `rainman74/avtr-1-custom` | Bewährte Basis / Referenz für die Linux-/WSL-Variante. Bleibt unangetastet. |
| `rainman74/avtr-1-win` | Neue Windows-x64-Variante. Enthält alle Windows-Anpassungen: DLL-Plugin, Engine-Build, Pfade, venv-unabhängige Build-Skripte. |
| `avaturn-live/avtr-1` | Original-Upstream; nur Referenz für spätere Upstream-Syncs, kein direkter Arbeits-Remote. |

### Anlegen (Phase 0, nicht in dieser Planungsaufgabe ausgeführt)

1. Leeres GitHub-Repo `rainman74/avtr-1-win` anlegen (Sichtbarkeit nach Vorgabe).
2. Inhalt von `avtr-1-custom` (`main`) als initialen Stand übernehmen, nicht den lokalen WSL-Arbeitsbaum mit `.pixi`, `.tools`, `.cache` kopieren.
3. Im neuen Repo:

   ```powershell
   git clone https://github.com/rainman74/avtr-1-custom.git avtr-1-win
   cd avtr-1-win
   git remote rename origin custom
   git remote add origin https://github.com/rainman74/avtr-1-win.git
   git push -u origin main
   ```

4. In Nora während der Entwicklung nach `server\avtr-1-win` klonen. `server\avtr-1` (WSL) bleibt als Fallback erhalten.
5. Alle Windows-Änderungen als kleine, nachvollziehbare Commits im neuen Repo; Nora selbst trackt nur Bridge, Start/Stop, Installer, Konfiguration und Doku. `.gitignore` muss `.pixi`, `.tools`, Caches, Modelle und venv-Dateien ausschließen.
6. Lizenz- und Third-Party-Hinweise von `avtr-1-custom` beibehalten; für das Windows-Plugin zusätzlich die Apache-2.0-Notiz der Grid-Sample-3D-Quelle aufnehmen.

**Upstream-Sync:** Gelegentlich `custom`/Original in einen separaten Branch ziehen und die Windows-Patches gezielt übernehmen, damit `avtr-1-win` nicht unbemerkt von der Basis auseinanderläuft.

---

## 2. Zielarchitektur auf Windows

```text
Nora/
├─ venv/                         bestehendes Haupt-venv: unverändert
├─ venv-avtr1/                   neues, separates Windows-venv (nicht in Git)
├─ python/                       bestehende CPython-3.12.15-Basis
├─ server/
│  ├─ avtr-1/                    WSL-Fallback (bleibt bis zur Abnahme)
│  ├─ avtr-1-win/                geklontes Windows-Repo (nicht in Git)
│  └─ avtr1_bridge/server.py     AVTR-1-Bridge, künftig auch native startbar
├─ models/
│  ├─ avtr-1/                    bisheriger WSL-Speicher (unangetastet)
│  └─ avtr-1-win/                Windows-Engines + Windows-Plugin (nicht in Git)
├─ scripts/
│  ├─ start_avtr1.ps1 / .cmd     neuer nativer Start (Vorschlag)
│  ├─ stop_avtr1.ps1 / .cmd      neuer nativer Stop (Vorschlag)
│  ├─ start_all.cmd
│  └─ 1st_install_all.cmd        ruft bei `avtr1` den Windows-Pfad auf
└─ config/nora.json              AVTR-1-Profil, `runtime`/Backend-Auswahl
```

### Venv-Entscheidung

**Eigenes `venv-avtr1` statt Haupt-venv.** Die AVTR-1-Linux-Umgebung wurde mit folgenden Versionen validiert:

| Paket | AVTR-1-WSL-Referenz | Nora-Hauptvenv (nicht ändern) |
|---|---|---|
| Python | 3.12 | 3.12.15 |
| PyTorch | 2.7.1+cu128 | 2.5.1+cu121 |
| TensorRT | 10.11.0.33 (CUDA 12) | 10.16.1.11 (CUDA 13) |
| ONNX Runtime GPU | 1.26.0 | 1.32.0 |
| NumPy | 2.0.0 | 2.5.5 |

Gründe für ein separates venv:

- AVTR-1 pinnt TensorRT `<=10.12`; das Hauptvenv hat TensorRT 10.16/CUDA 13.
- AVTR-1 erwartet PyTorch 2.7.x mit CUDA 12.8; das Hauptvenv nutzt 2.5.1 mit CUDA 12.1.
- Wav2Lip, SadTalker und Piper sollen nicht durch AVTR-1-Upgrades oder CUDA-/cuDNN-DLL-Konflikte gefährdet werden.
- Ein eigener Prozess mit eigenem `venv-avtr1`, eigenem `AVTR1_LOCAL_STORAGE` und eigener DLL-Suche ist sauber isolierbar.

Das neue venv wird mit der vorhandenen CPython-3.12.15-Basis erstellt. Die AVTR-1-Abhängigkeiten werden aus `avtr-1-win` selbst gepflegt (z. B. `requirements-windows.txt` oder `pyproject`-Erweiterung); der normale Nora-Installer bleibt davon unberührt.

**Windows-Verfügbarkeit (geprüft):** PyTorch `2.7.1+cu128` hat ein cp312-Windows-Wheel; ebenso die übrigen Kernpakete wie `soxr 0.4.0`, PyAV, `imageio-ffmpeg`, `onnxruntime-gpu 1.26.0`, `kornia`, `scikit-image`. Die kritische Paketierung ist TensorRT/CUDA auf Windows und das unten beschriebene Plugin.

---

## 3. Arbeitspakete

### AP1 – Windows-venv und Abhängigkeiten

- `venv-avtr1` mit `python\cpython-3.12.15-windows-x86_64-none\python.exe` anlegen.
- Abhängigkeiten aus `server\avtr-1-win\pixi.toml` / `pyproject.toml` als Windows-taugliche Liste pinnen; auf Linux-only Pixi-/Conda-Pakete verzichten:
  - Python/PyTorch/TensorRT: PyPI bzw. PyTorch-Wheel-Index,
  - `cuda-nvcc` und `ffmpeg`: vorhandene Windows-Toolchains/ffmpeg,
  - numpy, einops, anyio, soxr, soundfile, safetensors, imageio, imageio-ffmpeg, opencv-python-headless, kornia, scikit-image, av, huggingface_hub, fastapi, uvicorn, python-multipart, httpx, attrs, tenacity, tqdm.
- AVTR-1-Renderer als editierbare Installation aus `server\avtr-1-win` installieren.
- Keine Streaming-Abhängigkeiten wie `aiortc`, `openai`, `typer`, `structlog` für die Nora-Bridge mitnehmen, wenn sie nicht gebraucht werden.
- **Abnahmekriterium AP1:** `import torch, tensorrt, onnxruntime, avtr1_renderer` im neuen venv klappt; `torch.cuda.is_available()` ist `True`; `tensorrt.__version__` passt zur Zielversion.

### AP2 – TensorRT/CUDA für Windows festlegen

- Ziel: TensorRT 10.11/10.12 mit CUDA 12 in `venv-avtr1`; TensorRT-Bibliotheken und DLL-Suche pro Prozess setzen (analog zu `nora_paths.enable_tensorrt`, aber ohne das Hauptvenv zu mischen).
- Die Windows-TensorRT-Libs müssen exakt zur Python-TensorRT-Binding-Version passen; die vorhandenen Nora-CUDA-13-/TensorRT-10.16-DLLs dürfen **nicht** in den AVTR-1-Prozess gelangen.
- Falls TensorRT 10.11 auf Windows nicht verfügbar/kompatibel ist: zuerst **10.12** testen; ein Ausweichen auf 10.16/CUDA 13 nur als separater Versuch mit vollständigem Engine-Neubau, nicht als stiller Mischbetrieb.

### AP3 – Linux-Plugin durch Windows-DLL ersetzen

Die Renderer-Warp-Engine benötigt `libgrid_sample_3d_plugin.so` aus <https://github.com/SeanWangJS/grid-sample3d-trt-plugin> (Apache-2.0). Das Binary ist Linux-x64/CUDA 12/TensorRT 10.

**Verbindliche Leistungsanforderung: Die Windows-Plugin-DLL und die native Warp-TensorRT-Engine sind ein MUSS.** Es gibt im Zielzustand keinen ONNX-Runtime-Warp. Der ONNX-Fallback darf höchstens zur Fehlersuche dienen und ist kein Abnahmepfad.

- Apache-2.0-Quellcode des Plugins herunterladen und als Windows-x64-DLL bauen.
- Die benötigten Build-Werkzeuge sind bereits installiert: **Visual Studio Community 2026** bzw. die Visual Studio Build Tools 2022/2026 (MSVC x64) unter `C:\Program Files\Microsoft Visual Studio\18\Community` bzw. `C:\Program Files (x86)\Microsoft Visual Studio\...`. `cl` ist nur nicht auf dem normalen PATH; für den Plugin-Build wird eine Developer-Umgebung (`VsDevCmd.bat`/`vcvarsall.bat x64`) oder der passende Visual-Studio-CMake-Generator verwendet.
- Ebenfalls vorhanden: CMake (`D:\Apps\CMake\bin\cmake.exe`) und CUDA-12.9 (`C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v12.9`); `nvcc` muss für den Build ggf. explizit aus diesem Toolkit genommen werden, da auf PATH derzeit CUDA 13.5 zeigt. Es muss also **nichts zusätzlich installiert werden** – nur die Build-Umgebung korrekt gewählt werden.
- Plugin gegen dieselbe TensorRT-Version und CUDA-Version bauen, die später die Engines erzeugt/lädt.
- In `avtr-1-win` anpassen:
  - Artifact-/Pfaddefinition von `.so` auf `.dll`,
  - `ctypes`/`trt.init_libnvinfer_plugins`-Pfad,
  - Build-Skript `build_renderer_engines.py`/`build_engines.py` muss den Windows-Plugin-Build und den Warp-TRT-Build **zwingend** ausführen; ein fehlendes Plugin ist ein harter Fehler, kein optionaler Skip.
- Plugin-Unit-Test: DLL per `ctypes` laden, Creator registrieren, Warp-Engine bauen und deserialisieren.
- Warp-Engine muss nach dem Bau im echten AVTR-1-Pipeline-Load geladen werden; der Laufzeitpfad `find_engine_or_onnx("warp_network", ...)` muss im Erfolgsfall die `.engine` verwenden, nicht ONNX.
- **Abnahmekriterium:** `warp_network_b5_fp16.engine` existiert, wird mit dem Windows-Plugin geladen und der Warm-Render erreicht das Leistungsziel (siehe Abschnitt 4).
**Engine-Regel:** Bestehende WSL-`.engine`-Dateien nicht nach Windows kopieren. Sie sind an Linux/CUDA/TensorRT-ABI und das Linux-Plugin gebunden. Auf Windows neu bauen mit genau der späteren TensorRT-Version.

### AP4 – Engines auf Windows bauen

Zielspeicher: `models\avtr-1-win\main` (oder vergleichbarer, von WSL getrennter `AVTR1_LOCAL_STORAGE`).

| Engine | Pflicht im Zielzustand? | Plugin nötig? |
|---|---:|---:|
| `avtr1_encode_fp16.engine` | ja (Pflicht) | nein |
| `avtr1_decode_fp16.engine` | ja (Pflicht) | nein |
| `decoder_b5_fp16.engine` | ja (Pflicht) | nein |
| `modnet_b5_fp16.engine` | ja (Pflicht) | nein |
| `stitch_network_b5_fp16.engine` | ja (Pflicht) | nein |
| `hubert_lbs_fp16.engine` | ja (Pflicht) | nein |
| `warp_network_b5_fp16.engine` | ja (Pflicht) | ja (Windows-Plugin-DLL) |

- **Alle sieben TensorRT-Engines sind Pflicht.** Für maximale Leistung wird ausschließlich der TRT-Pfad abgenommen; ONNX Runtime bleibt nur Diagnose-/Notfallpfad für die Fehlersuche und ist kein akzeptierter Produktivbetrieb.
- `avtr1_encode`/`avtr1_decode` sind ohnehin zwingend; AVTR-1 hat keinen ONNX-Fallback.
- Modellgewichte/ONNX/Safetensors können aus dem HF-Cache bzw. den vorhandenen Modellen genutzt bzw. neu geladen werden; die Windows-Engines entstehen ausschließlich lokal.
- Build-Skripte so anpassen, dass `build_renderer_engines.py` alle erforderlichen Engines inklusive Warp-TRT und `build_engines.py` die vollständige Pipeline baut; fehlende Engine-Dateien oder ein fehlendes Plugin müssen den Build mit Fehler beenden.
- Nach jedem Build alle sieben Dateien auf Größe und den kompletten `Pipeline.from_artifacts`-Load prüfen; Warp muss als TRT-Engine geladen werden.

### AP5 – Bridge native machen

`server\avtr1_bridge\server.py` ist bereits FastAPI/Python und überwiegend plattformneutral. Anpassungen in Nora:

- WSL-Pfadfunktionen (`_to_wsl_path`, `_to_windows_path`) durch native Windows-Pfadbehandlung ersetzen oder klar als WSL/Mounted-Pfad nur im Legacy-Fallback lassen.
- `AVTR1_LOCAL_STORAGE` auf `models\avtr-1-win` setzen; `XDG_CACHE_HOME`/`HF_HOME` auf Nora-interne Cachepfade.
- Bridge mit `venv-avtr1\Scripts\python.exe` starten, z. B. `scripts\start_avtr1.ps1` → versteckter Prozess über `launch_hidden.py` (wie andere Nora-Worker), PID/Health-Check auf 8798.
- Stop-Skript: Bridge-Prozess beenden, PID-Datei aufräumen.
- `start_all.cmd` und `stop_all.ps1`: AVTR-1 nativ starten/stoppen, wenn `venv-avtr1`/`server\avtr-1-win` vorhanden; WSL-Start nur noch im Legacy-Fallback.
- Bridges parallel nicht auf demselben Port betreiben; für A/B-Tests nacheinander starten oder separaten Port konfigurieren.

### AP6 – Nora-Konfiguration und Installer

- AVTR-1-Profil `video.engine.profiles.avtr1` bleibt der öffentliche Name; ein optionales Feld `runtime` (`windows`/`wsl`) steuert das Backend. Standard bis zur Abnahme: WSL; nach Abnahme: Windows.
- AVTR-1-Installer:
  - neuer nativer Pfad von `1st_install_all.cmd avtr1`,
  - `venv-avtr1` anlegen/aktualisieren,
  - `avtr-1-win` klonen/aktualisieren, Abhängigkeiten installieren,
  - Modelle nach `models\avtr-1-win` laden,
  - Plugin-DLL und alle sieben TensorRT-Engines bauen (Plugin/Warp-TRT zwingend; Abbruch bei Fehler),
  - keine WSL2-/Ubuntu-Voraussetzung mehr im nativen Pfad; MSVC/CMake nur für den Plugin-Build,
  - `--dry-run`/`--help` bleiben erhalten,
  - Idempotenz: vorhandene venv/Modelle/Engines werden nicht unnötig neu gebaut.
- `install_avtr1_wsl.*`, `start_wsl.*`, `stop_wsl.*` bleiben als Legacy-Fallback liegen, bis der native Weg abgenommen ist; danach als optional dokumentieren oder entfernen.
- `AVTR1_INSTALL.md` und `README.md` um den nativen Windows-Weg ergänzen (AVTR-1 immer als „AVTR-1“ bezeichnen).

---

## 4. Validierung und Abnahme

### Teststufen

1. **Import-/Versionscheck:** venv, Torch-CUDA, TensorRT/CUDA-12, ONNX Runtime CUDA Provider.
2. **Plugin-/Warp-Test (Pflicht):** DLL laden, Creator registrieren, Warp-Engine bauen/deserialisieren, Warp-Inferenz gegen ONNX-Referenz vergleichen und sicherstellen, dass die Pipeline die Warp-TRT-Engine nutzt.
3. **Engine-Test (Pflicht):** alle sieben Engine-Dateien nicht leer; `Pipeline.from_artifacts` lädt die vollständige TRT-Pipeline ohne Fehler; Warp-TRT wird nicht durch ONNX ersetzt.
4. **Offline-Render:** `generate_offline` mit `maria`/`plain_white`, vorhandenes Test-Audio; Dauer/VRAM messen.
5. **Referenztest:** `tests\avtr1_reference_900x636_test.py` mit der 900×636-Referenz; Ausgabe nativ 900×636 ohne Verzerrung/Background-Verlust.
6. **Bridge-Test:** `/health`, `/generate`, `/progress`; Job inkl. Fortschritt bis 100 %.
7. **Nora-End-to-End:** `POST /api/video` mit Browser-Referenz; Status `done`, MP4 abspielbar, Dauer/VRAM/Peak protokollieren.
8. **Betrieb:** `start_all`, `stop_all`, Installer-Wiederholung/Dry-Run, Neustart, paralleler PC-Betrieb; Android/Video-Modus-Echo-Guard erneut prüfen.
9. **Vergleich mit WSL-Referenz:**

   - WSL kalt: ca. 19 s inkl. erstem Pipeline-Laden,
   - WSL warm: ca. 11–12 s bei 900×636,
   - VRAM-Peak ca. 5,4–5,8 GB auf RTX 3080 10 GB.
   
   Abnahmegrenzen für Windows werden nach dem ersten Lauf festgelegt; Ziel ist mindestens vergleichbare Qualität und keine schlechtere Warm-Renderzeit ohne triftigen Grund.

### Testmatrix

- 900×636 Browser-Referenz (Standard/hoch)
- 1280×720 oder weitere native Browser-Referenz (nur nach Engine-/Größentest)
- mit/ohne Crossfade, vorhandene `avatar_blur`-Einstellung
- Video-Modus mit AVTR-1 wie in Nora konfiguriert
- Android/UI-Regressionen nicht durch die Portierung verändern

---

## 5. Risiken und Gegenmaßnahmen

| Risiko | Wirkung | Gegenmaßnahme |
|---|---|---|
| Windows-Plugin-DLL baut mit MSVC/TensorRT 10 nicht sofort | kein akzeptierter Full-Speed-Betrieb | zuerst mit Developer-Umgebung/richtigem Generator und TensorRT/CUDA-Matching debuggen; ONNX-Warp ist nur Diagnose; WSL-Fallback bis dahin behalten |
| TensorRT-Versionen/CUDA-13/12 mischen sich | Ladefehler, cuDNN-Konflikte | separates venv/Prozess; explizite DLL-Suche; keine Kopien aus Hauptvenv |
| Linux-Engines werden versehentlich kopiert | Deserialisierungsfehler | getrennter `models\avtr-1-win`-Speicher; nur Windows-Neubau zulassen |
| Windows-Renderer bleibt hinter WSL zurück | UX-Regression | Plugin-DLL und alle sieben TRT-Engines vor Abnahme messen; Warm-Render-Ziel definieren; keine ONNX-Abnahme |
| Upstream-Abweichung | Updates schwer integrierbar | `avtr-1-win` als klar dokumentierter Fork; kleine Patches; regelmäßiger Abgleich mit `avtr-1-custom` |
| GPU-Speicher / parallele Jobs | OOM | Bridges bleiben single-job; Peak messen; andere GPU-Jobs nicht während AVTR-1-Rendering starten |
| Lizenz-/Third-Party-Pflichten | rechtlich | bestehende AVTR-1-/Apache-2.0-Hinweise mitnehmen, Plugin-Herkunft dokumentieren |
| Installer wird zu komplex | Nutzerfehler | zwei klare Pfade: nativ (Windows) und Legacy (WSL); `--dry-run`, idempotent, klare Prereq-Meldungen |

---

## 6. Reihenfolge, Aufwand, Abbruchpunkte

| Phase | Inhalt | Grober Aufwand | Abbruch-/Weiterpunkt |
|---|---|---:|---|
| 0 | `avtr-1-win` aus `avtr-1-custom` anlegen; lokale Struktur/venv vorbereiten | 0,25 Tag | Repo + saubere Trennung von WSL |
| 1 | Windows-venv + TensorRT/CUDA12; **Windows-Plugin-DLL bauen und unit-testen** | 1–2 Tage | **harte Voraussetzung**: ohne Plugin-DLL kein Full-Speed-Ziel |
| 2 | **alle sieben TRT-Engines inklusive Warp-TRT bauen**; `Pipeline.from_artifacts` und Offline-Render | 0,5–1 Tag | wenn Engine/Pipeline-Load scheitert: debuggen, nicht per ONNX abnehmen |
| 3 | Nora-Bridge/Start/Stop/Installer/Konfiguration/Doku | 0,5–1 Tag | Start/Stop idempotent, kein WSL-Zwang |
| 4 | Testmatrix, Leistungsmessungen, Abnahme, Cutover | 0,5–1 Tag | Abnahme gegen WSL-Referenz; nur Full-TRT-Pfad |

**Gesamt:** grob 2–4 Tage, abhängig fast ausschließlich davon, wie reibungslos der Plugin-Build mit MSVC/TensorRT 10 gelingt.

**Zuerst umsetzen:** Phase 0 + Phase 1. Die Windows-Plugin-DLL und danach die Warp-TRT-Engine sind der erste harte technische Gate; ohne sie wird die Portierung nicht als erfolgreich abgenommen. Der WSL-Fallback bleibt bis zur Abnahme erhalten, wird aber nicht als Zielarchitektur weiterentwickelt.

---

## 7. Cutover und Rollback

1. WSL2 bleibt bis zur vollständigen Abnahme aktiv und funktionsfähig.
2. Neue native Variante läuft parallel unter `server\avtr-1-win`, `venv-avtr1`, `models\avtr-1-win`; AVTR-1-Profil schaltet über `runtime` um.
3. Nach erfolgreicher Abnahme: `1st_install_all.cmd avtr1` installiert standardmäßig nativ; WSL-Skripte nur noch als Legacy-Fallback dokumentiert.
4. Bei Problemen: `runtime` auf WSL zurückstellen, WSL-Bridge starten; die alten Dateien unter `server\avtr-1` und `models\avtr-1` nicht vorher löschen.
5. Erst nach mehreren erfolgreichen nativen Läufen und ausdrücklicher Entscheidung WSL2-Voraussetzungen/Dateien entfernen.

## 8. Offene Entscheidungen vor der Umsetzung

- Wird `rainman74/avtr-1-win` öffentlich oder privat angelegt?
- Mit welcher Visual-Studio-Developer-Umgebung/Generator (MSVC x64 + CUDA 12.9 + TensorRT-Version) wird die Plugin-DLL gebaut? (MUSS-Kriterium, keine ONNX-Option)
- Soll der native AVTR-1-Installer `venv-avtr1` immer neu aufbauen oder wie bisher inkrementell ergänzen?
- Soll das alte WSL-Installationsskript langfristig als optionaler Fallback bleiben oder nach der Abnahme entfernt werden?
