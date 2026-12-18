# AVTR-1 Windows-Nativ-Plan (x64)

**Status:** Phase 0 erledigt: `rainman74/avtr-1-win` ist öffentlich angelegt und mit `avtr-1-custom` (`main`, Commit `eb1e5a8`) gespiegelt; Arbeitskopie unter `server\avtr-1-win`. Die Windows-Migration selbst ist noch nicht umgesetzt. Die laufende, validierte AVTR-1-Variante bleibt bis zur Abnahme WSL2.

**Ziel:** AVTR-1 auf **Windows x64 nativ** betreiben, mit einem eigenen Python-venv und ohne WSL2/Ubuntu/Pixi zur Laufzeit. In Nora entsteht dafür ein **eigenes Profil `avtr1-win`** (eigener Port, eigene Skripte, eigener Engine-Type). Das bestehende Profil `avtr1`, seine WSL-Bridge, seine Daten und sein Codepfad bleiben **vollständig unverändert**.

**Verbindliche Vorgaben:**

- `rainman74/avtr-1-win` ist **öffentlich** angelegt: <https://github.com/rainman74/avtr-1-win>.
- Der Windows-Port muss **ohne jeden Nora-Bezug** im Repository `avtr-1-win` funktionieren und dort eigenständig dokumentiert sein.
- Nora-spezifische Bridge-, Pfad- und Startlogik bleibt ausschließlich in Nora.
- Die Windows-Plugin-DLL und die native Warp-TensorRT-Engine sind Pflicht für maximale Geschwindigkeit.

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
| `rainman74/avtr-1-win` | **Öffentliches**, eigenständiges Windows-x64-Repo. Enthält die AVTR-1-Windows-Portierung inklusive DLL-Plugin, Engine-Build-Skripte und eigener Windows-Anleitung; **keine Nora-Pfade, keine Nora-Bridge und keine Nora-Konfiguration**. |
| `avaturn-live/avtr-1` | Original-Upstream; nur Referenz für spätere Upstream-Syncs, kein direkter Arbeits-Remote. |

### Anlegen (Phase 0 – erledigt)

**Erledigt:** Das öffentliche Repo `rainman74/avtr-1-win` wurde angelegt. Alle Refs von `avtr-1-custom` (Branch `main`, Commit `eb1e5a8`, keine weiteren Branches/Tags) wurden per Mirror-Push übernommen. Die Arbeitskopie liegt unter `server\avtr-1-win`; `origin` = `avtr-1-win`, `custom` = `avtr-1-custom`. Die übrigen Schritte dieses Abschnitts sind die Leitlinie für die nun folgende Migration.

1. Leeres **öffentliches** GitHub-Repo `rainman74/avtr-1-win` anlegen.
2. Inhalt von `avtr-1-custom` (`main`) als initialen Stand übernehmen, nicht den lokalen WSL-Arbeitsbaum mit `.pixi`, `.tools`, `.cache` kopieren.
3. Im neuen Repo:

   ```powershell
   git clone https://github.com/rainman74/avtr-1-custom.git avtr-1-win
   cd avtr-1-win
   git remote rename origin custom
   git remote add origin https://github.com/rainman74/avtr-1-win.git
   git push -u origin main
   ```

4. In Nora während der Entwicklung nach `server\avtr-1-win` klonen. `server\avtr-1` (WSL) bleibt als Fallback erhalten. Das neue Repo ist aber nicht von dieser Nora-Kopie abhängig und wird auch separat ausgecheckt/getestet.
5. Alle Windows-Änderungen als kleine, nachvollziehbare Commits im neuen Repo; Nora selbst trackt nur Bridge, Start/Stop, Installer, Konfiguration und Doku. `.gitignore` muss `.pixi`, `.tools`, Caches, Modelle und venv-Dateien ausschließen. Im neuen Repo dürfen keine Nora-Pfade, keine `server\avtr1_bridge`-Verweise und keine Nora-API-Konventionen nötig sein.
6. Lizenz- und Third-Party-Hinweise von `avtr-1-custom` beibehalten; für das Windows-Plugin zusätzlich die Apache-2.0-Notiz der Grid-Sample-3D-Quelle aufnehmen.

**Upstream-Sync:** Gelegentlich `custom`/Original in einen separaten Branch ziehen und die Windows-Patches gezielt übernehmen, damit `avtr-1-win` nicht unbemerkt von der Basis auseinanderläuft.

### Eigenständigkeit und öffentliche Anleitung in `avtr-1-win`

Der Windows-Port wird im öffentlichen Repo so vollständig dokumentiert, dass er **ohne Nora** benutzt werden kann. Dafür kommt eine eigene Anleitung ins Repo, z. B. **`WINDOWS_INSTALL.md`** (parallel zum bestehenden Upstream-README, von dessen README aus verlinkt):

- Voraussetzungen: Windows x64/amd64, NVIDIA-GPU, Visual Studio/MSVC-x64, CMake, CUDA 12.9, passende TensorRT-Version, Python 3.12.
- Repo klonen, eigenes venv anlegen, Abhängigkeiten installieren, TensorRT/CUDA-DLLs bereitstellen.
- Windows-Plugin-DLL bauen (MSVC Developer-Umgebung + CUDA 12.9 + TensorRT-Header/Libs) und testen.
- Modellgewichte über HuggingFace/`AVTR1_LOCAL_STORAGE` laden (`HF_TOKEN`).
- Alle sieben TensorRT-Engines bauen; Warp-TRT und Plugin zwingend.
- Eigenständige Beispiele: `generate_offline`, gewünschte Referenzgröße, Konsole/Environment-Variablen; keine Nora-Bridge nötig.
- Fehlerbehebung: TensorRT/CUDA-/DLL-Versionen, fehlendes Plugin, zu wenig VRAM, MSVC-/`nvcc`-Pfad.
- Alle Befehle und Pfade sind repo-relativ bzw. mit klaren Platzhaltern/Umgebungsvariablen beschrieben; keine `D:\Apps\nora`-Pfade, keine Nora-Ports/Profile, keine persönlichen Zugangsdaten.

Nora besitzt nur die Integrationsseite: Bridge, Profil `avtr1-win`, Start/Stop und Installer-Aufruf. Die AVTR-1-Windows-Pipeline selbst bleibt im öffentlichen Repo und damit auch ohne Nora nutzbar.

---

## 2. Zielarchitektur auf Windows

```text
Nora/
├─ venv/                         bestehendes Haupt-venv: unverändert
├─ venv-avtr1-win/                   neues, separates Windows-venv (nicht in Git)
├─ python/                       bestehende CPython-3.12.15-Basis
├─ server/
│  ├─ avtr-1/                    WSL-Fallback (bleibt bis zur Abnahme)
│  ├─ avtr-1-win/                geklontes Windows-Repo (nicht in Git)
│  └─ avtr1_bridge/server.py     AVTR-1-Bridge, künftig auch native startbar
├─ models/
│  ├─ avtr-1/                    bisheriger WSL-Speicher (unangetastet)
│  └─ avtr-1-win/                Windows-Engines + Windows-Plugin (nicht in Git)
├─ scripts/
│  ├─ start_avtr1_win.ps1 / .cmd neuer nativer Start für avtr1-win (Port 8799)
│  ├─ stop_avtr1_win.ps1 / .cmd  neuer nativer Stop für avtr1-win
│  ├─ start_all.cmd
│  └─ 1st_install_all.cmd        ruft bei `avtr1-win` den Windows-Pfad auf; `avtr1` bleibt WSL
└─ config/nora.json              neues Profil `avtr1-win`; bestehendes Profil `avtr1` unverändert
```

### Venv-Entscheidung

**Eigenes `venv-avtr1-win` statt Haupt-venv.** Die AVTR-1-Linux-Umgebung wurde mit folgenden Versionen validiert:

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
- Ein eigener Prozess mit eigenem `venv-avtr1-win`, eigenem `AVTR1_LOCAL_STORAGE` und eigener DLL-Suche ist sauber isolierbar.

Das neue venv wird mit der vorhandenen CPython-3.12.15-Basis erstellt. Die AVTR-1-Abhängigkeiten werden aus `avtr-1-win` selbst gepflegt (z. B. `requirements-windows.txt` oder `pyproject`-Erweiterung); der normale Nora-Installer bleibt davon unberührt.

**Windows-Verfügbarkeit (geprüft):** PyTorch `2.7.1+cu128` hat ein cp312-Windows-Wheel; ebenso die übrigen Kernpakete wie `soxr 0.4.0`, PyAV, `imageio-ffmpeg`, `onnxruntime-gpu 1.26.0`, `kornia`, `scikit-image`. Die kritische Paketierung ist TensorRT/CUDA auf Windows und das unten beschriebene Plugin.

---

## 3. Arbeitspakete

### AP1 – Windows-venv und Abhängigkeiten

- `venv-avtr1-win` mit `python\cpython-3.12.15-windows-x86_64-none\python.exe` anlegen.
- Abhängigkeiten aus `server\avtr-1-win\pixi.toml` / `pyproject.toml` als Windows-taugliche Liste pinnen; auf Linux-only Pixi-/Conda-Pakete verzichten:
  - Python/PyTorch/TensorRT: PyPI bzw. PyTorch-Wheel-Index,
  - `cuda-nvcc` und `ffmpeg`: vorhandene Windows-Toolchains/ffmpeg,
  - numpy, einops, anyio, soxr, soundfile, safetensors, imageio, imageio-ffmpeg, opencv-python-headless, kornia, scikit-image, av, huggingface_hub, fastapi, uvicorn, python-multipart, httpx, attrs, tenacity, tqdm.
- AVTR-1-Renderer als editierbare Installation aus `server\avtr-1-win` installieren.
- Keine Streaming-Abhängigkeiten wie `aiortc`, `openai`, `typer`, `structlog` für die Nora-Bridge mitnehmen, wenn sie nicht gebraucht werden.
- **Abnahmekriterium AP1:** `import torch, tensorrt, onnxruntime, avtr1_renderer` im neuen venv klappt; `torch.cuda.is_available()` ist `True`; `tensorrt.__version__` passt zur Zielversion.

### AP2 – TensorRT/CUDA für Windows festlegen

- Ziel: TensorRT 10.11/10.12 mit CUDA 12 in `venv-avtr1-win`; TensorRT-Bibliotheken und DLL-Suche pro Prozess setzen (analog zu `nora_paths.enable_tensorrt`, aber ohne das Hauptvenv zu mischen).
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

### AP5 – Bridge native machen (nur für das neue Profil `avtr1-win`)

`server\avtr1_bridge\server.py` ist bereits FastAPI/Python und überwiegend plattformneutral. Anpassungen in Nora für das neue Profil; die bestehende WSL-Bridge auf Port 8798 bleibt unverändert:

- WSL-Pfadfunktionen (`_to_wsl_path`, `_to_windows_path`) durch native Windows-Pfadbehandlung ersetzen oder klar als WSL/Mounted-Pfad nur im Legacy-Fallback lassen.
- `AVTR1_LOCAL_STORAGE` für das neue Profil auf `models\avtr-1-win` setzen; `XDG_CACHE_HOME`/`HF_HOME` auf Nora-interne Cachepfade.
- Bridge mit `venv-avtr1-win\Scripts\python.exe` starten, z. B. `scripts\start_avtr1_win.ps1` → versteckter Prozess über `launch_hidden.py` (wie andere Nora-Worker), PID/Health-Check auf **Port 8799**.
- Stop-Skript `stop_avtr1_win.ps1`: nur diesen Bridge-Prozess beenden, PID-Datei aufräumen.
- `start_all.cmd`/`stop_all.ps1`: bestehende WSL-Aufrufe für `avtr1` (Port 8798) bleiben unverändert. Der neue native Start/Stop ist für `avtr1-win` separat und darf `avtr1` weder stoppen noch starten noch dessen Dateien berühren.
- Beide Brücken können getrennt laufen: `avtr1` auf 8798 (WSL) und `avtr1-win` auf 8799 (native Windows). Keine gemeinsame PID-/Logdatei, kein gemeinsamer Port, kein gemeinsames Engine-Verzeichnis.

### AP6 – Nora-Konfiguration und Installer: neues Profil `avtr1-win`

- Neues, unabhängiges Video-Profil **`video.engine.profiles.avtr1-win`**:
  - eigener Engine-Type **`avtr1-win`** (oder eigener Codepfad; bestehender Type `avtr1` bleibt unverändert),
  - `url: "http://127.0.0.1:8799"`,
  - `background`, `timeout_s`, ggf. `prewarm` wie beim AVTR-1-Profil, aber eigene Werte,
  - eigene Engine-Ausgabe/Dateinamen, z. B. `avtr1-win.mp4`, damit keine Dateien des `avtr1`-Profils geteilt/überschrieben werden.
- **Bestehendes Profil `video.engine.profiles.avtr1` wird nicht editiert:** Port 8798, `wsl_distro`, WSL-Start/Stop, Installer `avtr1`, WSL-Bridge, `models\avtr-1`, `server\avtr-1`, Pixi-Umgebung und `render_avtr1()` bleiben für `avtr1` funktional unverändert. Kein `runtime`-Feld im alten Profil, kein stiller Fallback, keine geänderte Priorität.
- In `server\app.py`: separater Dispatch-Zweig `engine == "avtr1-win"` und ein eigener Renderpfad/Adapter (z. B. `render_avtr1_win`), der die native Bridge auf 8799 anspricht. Der bestehende `avtr1`-Zweig und `render_avtr1()` werden nicht umgebaut.
- Aktives `video.engine.profile` bleibt zunächst `avtr1`; für Tests/Umstellung wird explizit auf `avtr1-win` umgeschaltet. Der Installer darf das aktive Profil nicht heimlich ändern.
- Installer:
  - bestehender Aufruf `scripts\1st_install_all.cmd avtr1` bleibt unverändert der WSL-Pfad.
  - neuer nativer Aufruf **`scripts\1st_install_all.cmd avtr1-win`** (Alias optional, aber dokumentiert) mit eigenem Windows-Skript:
    - `venv-avtr1-win` anlegen/aktualisieren,
    - `avtr-1-win` aus GitHub klonen/aktualisieren,
    - Windows-Abhängigkeiten und TensorRT/CUDA12 installieren,
    - Modelle nach `models\avtr-1-win` laden,
    - Plugin-DLL und alle sieben TensorRT-Engines bauen (Abbruch bei Fehler),
    - `--dry-run`/`--help` um `avtr1-win` ergänzen; `avtr1`-Hilfe und Ablauf bleiben erhalten.
  - `scripts\install_avtr1_wsl.*`, `start_wsl.*`, `stop_wsl.*` bleiben für `avtr1` unverändert.
- `AVTR1_INSTALL.md` und `README.md`: neues Profil `avtr1-win` und nativen Aufruf dokumentieren; das bestehende `avtr1`-Verhalten ausdrücklich als unverändert beschreiben. Die Windows-Portierungsanleitung für das öffentliche Repo liegt separat in `avtr-1-win` (siehe oben).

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
| `avtr1-win` verändert versehentlich Profil/Codepfad `avtr1` | WSL-Pfad/Profil kaputt oder Verhalten geändert | strikt getrennte Profile/Dateien/Ports/Skripte; bestehende `avtr1`-Pfade nicht editieren; Regressionstest für `avtr1`-WSL-Render vor/nach der Integration |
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

1. WSL2/Profil `avtr1` bleibt bis zur vollständigen Abnahme aktiv und unverändert funktionsfähig.
2. Neue native Variante läuft parallel unter `server\avtr-1-win`, `venv-avtr1-win`, `models\avtr-1-win`, Port 8799 und dem eigenen Profil `avtr1-win`.
3. Nach erfolgreicher Abnahme wird das Profil `avtr1-win` vom Nutzer explizit ausgewählt bzw. als aktives Profil konfiguriert; `avtr1` bleibt als eigenes Profil und WSL-Fallback erhalten.
4. Bei Problemen mit `avtr1-win`: dessen Bridge stoppen und wieder `avtr1` aktivieren; `avtr1`-Dateien/Bridge/Port 8798 wurden nie verändert.
5. `avtr1`-WSL-Installation, `install_avtr1_wsl.*`, `start_wsl.*`, `stop_wsl.*`, `server\avtr-1`, `models\avtr-1` und `server\avtr1_bridge\server.py` werden durch die Windows-Migration nicht gelöscht/überschrieben. Eine spätere Entfernung wäre eine getrennte, ausdrückliche Entscheidung.

## 8. Offene Entscheidungen vor der Umsetzung

- Mit welcher Visual-Studio-Developer-Umgebung/Generator (MSVC x64 + CUDA 12.9 + TensorRT-Version) wird die Plugin-DLL gebaut? (MUSS-Kriterium, keine ONNX-Option)
- Soll der native AVTR-1-Installer `venv-avtr1-win` immer neu aufbauen oder wie bisher inkrementell ergänzen?
- Der `avtr1`-WSL-Pfad bleibt unabhängig von der Windows-Migration bestehen und wird nicht automatisch entfernt.
