# AVTR-1 unter Windows – Installations- und Validierungsanleitung

**Stand:** 18.12.2026, **Build 319**, Build-Commit `56ae6c1`  
**Aktiver Pfad:** **`avtr1-win`** – native Windows-Bridge auf Port 8799, gemeinsames Nora-`venv`, Standardbundle `sm86` (RTX 30; `AMPERE_PLUS` optional für RTX 40/50).  
**AVTR-1-Stände:** native Quelle/Modelle `server\avtr-1-win` (Commit `c34c37c`), WSL-Fallback `server\avtr-1` (Commit `eb1e5a8`) und `models\avtr-1` (Linux-Engines) sind jetzt Bestandteil des Nora-Repos (Git LFS).  
**WSL-Fallback:** Das WSL2-Profil `avtr1` auf Port 8798 bleibt erhalten und wird über `video.engine.profile` gewählt (oder gestartet, wenn die native AVTR-1-Installation fehlt). `start_all.cmd` startet immer nur eine Bridge.

Die frühere WSL2-Anleitung bleibt als historische Referenz und für den Fallback erhalten. Die aktuellen Installationsbefehle sind:

```bat
scripts\1st_install_all.cmd avtr1-win   :: nativer Standard (empfohlen)
scripts\1st_install_all.cmd avtr1       :: WSL2-Fallback
```

Für beide ist kein HuggingFace-Token und kein GitHub-Clone mehr nötig: Quellcode, Modelle und Engines kommen per Git LFS aus dem Nora-Repo. Die Hilfe gibt es mit `scripts\1st_install_all.cmd --help` bzw. `-h`.

**Nativer Windows-Pfad `avtr1-win`:** `scripts\1st_install_all.cmd avtr1-win` bzw. `scripts\install_avtr1_win.cmd` nutzt die gebündelten Quellen unter `server\avtr-1-win`, das vorhandene gemeinsame Nora-`venv` und validiert das native **sm86**-Bundle. Modelle, Engines und Plugin-DLL sind im Nora-Repo per Git LFS enthalten. Der bestehende `avtr1`-WSL-Pfad bleibt unverändert. `--dry-run` und `--help` werden unterstützt.

---

## 1. Ziel und Ablage

- AVTR-1 läuft in **WSL2 mit Ubuntu 24.04.x LTS** (validiert auf Ubuntu 24.04.3 LTS); WSL2 ist nur die Linux-Laufzeit.
- Im Nora-README ist diese WSL2-/Ubuntu-Voraussetzung genannt und auf diese Anleitung verlinkt; eine Anleitung zur Installation von WSL2/Ubuntu wird dort nicht dupliziert.
- **Alle AVTR-1-Dateien liegen unter dem Nora-Ordner auf Windows:**
  - Quellcode/Repo: `D:\Apps\nora\server\avtr-1`
  - Linux-Pixi-Umgebung: `D:\Apps\nora\server\avtr-1\.pixi`
  - Linux-Pixi-Binary: `D:\Apps\nora\server\avtr-1\.tools\bin\pixi`
  - Caches: `D:\Apps\nora\server\avtr-1\.cache`
  - Modelle/Engine-Artefakte: `D:\Apps\nora\models\avtr-1` (AVTR verwendet darin den Unterordner `main`)
- Aus WSL ist das alles unter `/mnt/d/Apps/nora/...` sichtbar. Es werden keine AVTR-Quellen, venvs oder Gewichte im WSL-Home benötigt.
- Der Pfad zum Modellverzeichnis wird aus dem Nora-Installationsordner abgeleitet und WSL als `AVTR1_LOCAL_STORAGE` übergeben (kein hartes `D:`); dadurch funktioniert ein Umzug von Nora z. B. nach `E:\Tools\nora`.

---

## 2. Bereits validierter Stand (P0)

| Schritt | Status | Ergebnis |
|---|---|---|
| WSL2 Ubuntu vorhanden und startbar | ✅ validiert | WSL-Kernel `6.18.58.1-microsoft-standard-WSL2` |
| GPU-Durchreichung in WSL | ✅ validiert | `NVIDIA GeForce RTX 3080, 10240 MiB, 621.47` |
| Grundwerkzeuge | ✅ | `git`, `python3` 3.12.3 vorhanden |
| Linux-`pixi` | ✅ | `pixi 0.87.0` unter `D:\Apps\nora\server\avtr-1\.tools\bin\pixi` (aus WSL ausführbar) |
| AVTR-1-Repo unter Nora | ✅ | `D:\Apps\nora\server\avtr-1`, Commit `eb1e5a8` |
| Pixi-Umgebung unter Nora | ✅ | `D:\Apps\nora\server\avtr-1\.pixi\envs\default`, Python 3.12.0; `pixi info` zeigt Cache/Env/Bin unter `server\avtr-1` |
| Pixi-Caches unter Nora | ✅ | `D:\Apps\nora\server\avtr-1\.cache\rattler`, `.cache\huggingface` |
| Modellverzeichnis | ✅ validiert | `AVTR1_LOCAL_STORAGE=/mnt/d/Apps/nora/models/avtr-1`; Storage-Root ist `models\avtr-1\main` |
| Modell-Download | ✅ vollständig | Aus dem Nora-Repo per Git LFS: 2,7 GB, alle Artefakte unter `D:\Apps\nora\models\avtr-1\main` |
| TRT-Engine-Build | ✅ | 7 AVTR-1/Renderer/HuBERT-Engines unter `...\main\renderer_runtime_artifacts_cc` bzw. `...\speech2motion_runtime_artifacts_cc`; Gesamtgröße Modellordner jetzt 3,8 GB |
| Offline-Test | ✅ | `--speech fe10956e358c.wav` (7,70 s), Avatar `maria`, Background `plain_white`: 195 Frames / 7,8 s MP4 erzeugt |
| P0-Messung (kalt) | ✅ | Gesamtlauf **85,25 s** inkl. Pipeline-Laden; späte Chunks ca. **167 ms**; gemessenes GPU-Peak **5.628 MiB** |
| Custom-Avatar `avatar_base.png` | ✅ | **Wichtig:** nicht das quadratische Original direkt kopieren – der AVTR-Loader resized stumpf auf 1280×720 und verzieht das Gesicht. Korrekt ist ein 16:9-Porträt **1280×720**, bei dem das 1024×1024-Original proportional auf 720×720 eingepasst und die Seiten mit weich auslaufendem Hintergrund ergänzt werden. So erzeugt `nora.png` ein sauberes Video: 195 Frames / 7,8 s, **6,13 s**, ca. **152 ms/Chunk** |
| Warmlauf im selben Prozess | ✅ | Pipeline-Laden **10,33 s**; Jobs `maria` 7,20 s, `maria` 6,63 s, `nora` 6,13 s; GPU-Peak **5.765 MiB**; kein Modell-Neuladen pro Job |
| Direkte 900×636-Browserreferenz | ✅ | Mit `Pipeline.from_artifacts(out_size=(636, 900))` direkt, ohne Zuschneiden: 195 Frames / 7,8 s, 7,06 s Render, ~174 ms/Chunk, Peak 5.464 MiB; 900×636 Ausgabe unverzerrt. Datei: `videos\avtr1_p0_ref900_direct.mp4` |
| Original-Hintergrund bei RGBA-Referenz | ✅ behoben | Browser-PNG hat Alpha 255, ist aber 4-kanalig. AVTR wertet 4 Kanäle als „transparent“ und ersetzt den Hintergrund durch `plain_white`. Nach Entfernen des Alpha-Kanals (RGB, 3 Kanäle) bleibt der beige Canvas-Hintergrund erhalten. |

---

## 3. Validierte Einrichtung unter Nora

### 3.1 WSL/GPU prüfen

Aus Windows PowerShell:

```powershell
wsl.exe -d Ubuntu -- nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader
```

Erwartet / validiert:

```text
NVIDIA GeForce RTX 3080, 10240 MiB, 621.47
```

### 3.2 AVTR-1-Repo unter Nora

Der Quellcode liegt unter `D:\Apps\nora\server\avtr-1`. Aus WSL ist das `/mnt/d/Apps/nora/server/avtr-1`:

```bash
cd /mnt/d/Apps/nora/server/avtr-1
git rev-parse HEAD
# eb1e5a89ed7bec3debe712b090efd676b3a420bd
```

Das Linux-`pixi`-Binary wurde aus `~/.pixi/bin/pixi` nach `server\avtr-1\.tools\bin\pixi` kopiert und von dort ausgeführt. Es funktioniert direkt von DrvFs.

### 3.3 Pixi-Umgebung unter Nora

Die frühere Installation in `/home/karlheinz/avtr-1` wurde nach `server\avtr-1` verlagert; die Rattler-Caches wurden nach `server\avtr-1\.cache` verschoben. Die Umgebung wurde am neuen Ort mit dem Windows-Pfad neu erstellt:

```bash
TARGET=/mnt/d/Apps/nora/server/avtr-1
export PIXI_HOME="$TARGET/.tools"
export XDG_CACHE_HOME="$TARGET/.cache"
export HF_HOME="$TARGET/.cache/huggingface"
export AVTR1_LOCAL_STORAGE=/mnt/d/Apps/nora/models/avtr-1
cd "$TARGET"
"$PIXI_HOME/bin/pixi" install
"$PIXI_HOME/bin/pixi" run python --version
```

Validiert: `Python 3.12.0`; `pixi info` meldet:

```text
Cache dir:        /mnt/d/Apps/nora/server/avtr-1/.cache/rattler/cache
Bin dir:          /mnt/d/Apps/nora/server/avtr-1/.tools/bin
Environment dir:  /mnt/d/Apps/nora/server/avtr-1/.tools/envs
```

> Mit `PIXI_HOME=server\avtr-1\.tools` liegen Binary und globale Env-Ordner dort; die projektbezogene Umgebung läuft in `server\avtr-1\.pixi` (Python 3.12.0 validiert). Beide Pfade sind unter Windows. Die fertigen Skripte `start_wsl.cmd` / `stop_wsl.cmd` setzen diese Variablen automatisch.

### 3.4 Modellverzeichnis dynamisch setzen (validiert)

Windows: `D:\Apps\nora\models\avtr-1` bzw. `%APPPATH%\nora\models\avtr-1`  
WSL: `/mnt/d/Apps/nora/models/avtr-1`

Beim Downloadlauf wurde bestätigt:

```text
AVTR1_LOCAL_STORAGE=/mnt/d/Apps/nora/models/avtr-1
Storage: /mnt/d/Apps/nora/models/avtr-1/main
```

Die heruntergeladenen Dateien liegen unter `D:\Apps\nora\models\avtr-1\main\...` (ca. 879 MB). Der Unterordner `main` gehört zum AVTR-Modellverzeichnis.

---

## 4. Modelle und Quellen aus dem Nora-Repo (kein HF-Token nötig)

Die AVTR-1-Quellen (`server\avtr-1`), die WSL-Modelle/Engines (`models\avtr-1`) und die native Runtime (`server\avtr-1-win`) werden mit dem Nora-Repo per Git LFS ausgeliefert. Ein HuggingFace-Konto, `HF_TOKEN` oder ein manueller Download sind **nicht** erforderlich. Nach einem frischen Klon genügt:

```powershell
git lfs install
git lfs pull
```

`scripts\install_avtr1_wsl.ps1` bzw. `server/avtr1_bridge/install_wsl.sh` prüfen die gebündelten Dateien und überspringen jeden externen Modell-Download. Fehlen Quellen oder Modelle, muss zuerst `git lfs pull` im Nora-Checkout ausgeführt werden. Die `HF_HOME`-Variable bleibt lediglich ein lokaler Cachepfad innerhalb von `server\avtr-1\.cache`; sie enthält kein Token und wird nicht für einen Download benötigt.

---

## 5. P1–P3: Bridge, Nora-Profil, Start/Stop (validiert)

### 5.1 P1 – AVTR-1-Bridge

- Code: `server\avtr1_bridge\server.py` (läuft im WSL-Pixi-Env unter `/mnt/d/Apps/nora/server/avtr-1`).
- Endpunkte: `GET /health`, `GET /avatars`, `POST /generate`, `GET /progress?id=...`.
- Pipeline und Avatar werden im Bridge-Prozess gecacht; gleiche Referenz+Größe werden ohne Neuladen bedient. Bei neuer Viewport-Größe wird die Pipeline mit neuem `out_size=(H,W)` neu geladen (~10 s).
- Referenz pro Job: `POST /generate` nimmt `wav`, `reference`, `out`, `background`, `job_id` (Windows- und WSL-Pfade werden akzeptiert). Opake RGBA-Referenzen werden auf RGB reduziert (Hintergrund bleibt), echte Transparenz nutzt Matting.
- Getestet aus Windows: `/health` = 200, `/generate` mit 900×636-Referenz → 195 Frames, 6,85 s Render, 18,49 s inklusive Pipeline-/Avatar-Laden, exakt 900×636.

### 5.2 P2 – Nora-Profil

- `config\nora.json` enthält `video.engine.profiles.avtr1` (`type: avtr1`, `url: http://127.0.0.1:8798`, `wsl_distro: Ubuntu`, `background: plain_white`, `timeout_s: 300`).
- Für den Test ist `video.engine.profile` auf **`avtr1`** gestellt; SadTalker bleibt als Profil erhalten. Der bestehende Video-Button startet das konfigurierte Profil; am Video-Modus-/Wav2Lip-Lebenszyklus wurde nichts geändert.
- `server\app.py`: `render_avtr1()` + Engine-Weiche; nutzt **`job["reference"]`** und `reference_width/height`; der AVTR-Pfad verwendet keine Wav2Lip-/HDTR-Komponenten. SadTalker-Bedingungen wurden auf `engine == "sadtalker"` eingeengt, damit AVTR-1 nicht versehentlich den SadTalker-Fallback startet.
- Fortschritt: Bridge `/progress` wird auf Noras 20–80 %-Band abgebildet; Status/Fehler bleiben im bestehenden `VIDEO_JOBS`-Schema.
- End-to-End getestet über `POST /api/video` mit Browser-Referenz 900×636: Job `63f39dadf114` → `status: done`, 900×636, 19,2 s inklusive erstem Pipeline-Laden; ein vorheriger Warm-Job war in 11,6 s fertig.

### 5.3 P3 – Start/Stop/Doku

- `scripts\start_wsl.cmd` → PowerShell `start_wsl.ps1` → WSL `server/avtr1_bridge/start_bridge.sh`: startet die Bridge, wartet auf `/health`; getestet: 26 s bis bereit (Importe). `scripts\start_all.cmd` ruft `start_wsl.cmd` automatisch mit auf, wenn die AVTR-1-Installation vorhanden ist; `stop_all.ps1` ruft `stop_wsl.ps1` auf.
- `scripts\stop_wsl.cmd` → `stop_wsl.ps1` → `stop_bridge.sh`: beendet Bridge und Pixi-Kindprozess; Port 8798 danach frei. `scripts\stop_all.ps1` ruft `stop_wsl.ps1` ebenfalls auf.
- Installationspfad WSL-Fallback: `scripts\1st_install_all.cmd avtr1` → `scripts\install_avtr1_wsl.cmd` → `server/avtr1_bridge/install_wsl.sh`; Quellen und Modelle kommen aus dem gebündelten Nora-Repo (kein Git-Clone, kein HF-Download). `pixi install` erstellt die Linux-Umgebung, fehlende Engines werden nur bei Bedarf gebaut. `--dry-run` für `install_avtr1_wsl.cmd` und `1st_install_all.cmd avtr1 --dry-run` validiert.
- `README.md`: WSL2 mit **Ubuntu 24.04.x LTS** (validiert 24.04.3 LTS) als Voraussetzung genannt; optionaler Aufruf `scripts\1st_install_all.cmd avtr1`, `--help`/`-h`, Start-/Stop-Befehle und AVTR-Profil sind beschrieben; Verweis auf diese Anleitung ist gesetzt.
- `AVTR1_INSTALL.md` (diese Datei) liegt im Nora-Root.

### 5.4 Installation über `1st_install_all.cmd avtr1` / `avtr1-win`

Voraussetzungen:

1. **Nativer Pfad `avtr1-win`:** Windows x64, NVIDIA-GPU, Git LFS und das vorhandene gemeinsame Nora-`venv` (aus `install_env.cmd`). Kein WSL, kein HF_TOKEN.
2. **WSL-Fallback `avtr1`:** WSL2 mit Ubuntu 24.04.x LTS und NVIDIA-GPU-Passthrough. Quellen (`server\avtr-1`) und Modelle (`models\avtr-1`) sind im Nora-Repo per Git LFS; HF_TOKEN wird nicht mehr benötigt.
3. Freier Platz für die gebündelten Quellen/Modelle (Git LFS); `pixi install` kann für die Linux-Umgebung zusätzlich Pakete laden.

Hilfe und Trockenlauf:

```bat
scripts\1st_install_all.cmd --help
scripts\1st_install_all.cmd -h
scripts\1st_install_all.cmd avtr1-win --dry-run
scripts\1st_install_all.cmd avtr1 --dry-run
```

Ablauf:

1. Normale Nora-Erstinstallation (Git LFS, `install_env`, `install_models`, Zertifikate, Firewall).
2. **`avtr1-win`:** `install_avtr1_win.cmd` prüft GPU und gemeinsames venv, ergänzt fehlende AVTR-1-Hilfspakete additiv, nutzt die gebündelten Quellen/Modelle/Engines aus `server\avtr-1-win` und validiert die native Pipeline mit `AVTR1_ENGINE_BUNDLE=sm86`. Kein Clone, kein Engine-Neubau, kein HF-Download.
3. **`avtr1` (WSL-Fallback):** `install_avtr1_wsl.cmd` → `install_wsl.sh` prüft WSL/GPU, nutzt die gebündelten Quellen und Modelle, installiert bei Bedarf das Linux-`pixi` und erstellt die Linux-Umgebung mit `PIXI_HOME`/`XDG_CACHE_HOME`/`HF_HOME` unterhalb von `server\avtr-1`. Fehlende Engines werden mit `pixi run build-trt-engines` gebaut; die sieben Engines und die Pipeline werden validiert.
4. Bereits vorhandene Dateien werden nicht überschrieben; der Schritt ist wiederholbar.
5. Der Aufruf ohne AVTR-Argument bleibt die normale Nora-Installation.

### 5.5 Isolierter Test der optionalen Installation (validiert)

Unter `D:\Apps\nora-test\avtr1_install_harness` wurde eine vollständige Nora-Testwurzel mit **Stub-Installern** für `install_env`, `install_models`, `trust_ca`, `open_firewall` und einem **gefakten `wsl.exe`** angelegt. Ergebnisse:

- `1st_install_all.cmd --help` und `-h`: Usage mit optionalem `avtr1`, `--dry-run`, `-n`, Voraussetzungen; Exitcode 0.
- `1st_install_all.cmd avtr1 --dry-run`: zeigt den optionalen AVTR-1-Schritt, ändert nichts; Exitcode 0.
- `1st_install_all.cmd --dry-run` ohne `avtr1`: unverändert, kein optionaler Schritt.
- `1st_install_all.cmd avtr1` (voll, gemockt): ruft nacheinander die Stub-Installer und das echte `install_avtr1_wsl.cmd` → `install_avtr1_wsl.ps1` → gefaktes `wsl.exe` auf; das gefakte `wsl.exe` protokolliert den Aufruf von `install_wsl.sh` mit dem Testwurzel-Pfad; keine echte WSL-Änderung.
- Zusätzlich wurde das echte `install_wsl.sh` im Testwurzel-Verzeichnis mit einer **gefakten `pixi`** ausgeführt:
  - Lauf 1: `pixi install`, Modell-Download-Aufruf und Engine-Build werden ausgeführt; 7 Dummy-Engines entstehen nur unter `D:\Apps\nora-test\...`.
  - Lauf 2: `TensorRT engines already present - skipping build`; Exitcode 0. Die echte Pipeline-Ladevalidierung des Skripts ist in der gefakten Umgebung ein Fake-Aufruf; auf der realen Installation wurde sie durch den erfolgreichen Offline-Render (195 Frames) bereits praktisch bestätigt.
- Die Testwurzel ist von der echten Nora-Installation getrennt; der laufende Server unter `D:\Apps\nora` wurde für diese Tests nicht benutzt/neu gestartet.


---

## 6. Aktueller Stand und offene Punkte (18.12.2026)

- **Native Integration umgesetzt:** Profil `avtr1-win` (Port 8799) ist aktiv; `avtr1` (WSL, 8798) bleibt als Fallback. `start_all.cmd` wählt die Bridge nach `video.engine.profile` und startet immer nur eine.
- **Modelle/Quellen im Nora-Repo:** `models\avtr-1`, `server\avtr-1`, `server\avtr-1-win`, `models\whisper\whisper-large-v3-turbo` und `models\whisper\ggml-silero-v6.2.0.bin` werden per Git LFS verteilt. Laufzeit-Caches (`.cache`, `.pixi`, `.tools`, `.wsl-home`, `.git`) bleiben lokal.
- **Messung RTX 3080 (Build 293, FP32-Decoder):** 1280×720, 60,2 s, 1505 Frames im gemeinsamen venv mit sm86: 92,1 s Test / 95,6 s Wall (292 ms/Chunk), 0 CUDA-720. AMPERE_PLUS: 128,0 s Test / 131,3 s Wall (404 ms/Chunk) – auf RTX 30 nicht verwenden. 900×636 nativ warm: 10,6 s (266 ms/Chunk); WSL-Referenz ~6,1–7,1 s (~152–174 ms/Chunk). 640×240 wurde nativ bestätigt, ist aber kaum schneller als 900×636, da der Großteil der Arbeit auflösungsunabhängig ist.
- **Mixed-Precision-Decoder (Build 314, nativer Default):** Der Decoder ist jetzt FP16 mit 16 auf FP32 gepinnten InstanceNormalization-Layern (`decoder_b5_fp16_pinned.engine`), statt komplett FP32. Der frühere All-FP16-Decoder erzeugte CUDA error 720; die gepinnte Variante läuft mit 0 Fehlern. Messung mit identischer 5-s-WAV/900×740: nativ 4,12 s Render / 158,2 ms pro Chunk (vorher FP32 7,00 s / 273,2 ms), WSL 3,93 s / 151,4 ms. Bildvergleich gegen FP32: 37,0 dB PSNR. Der ursprüngliche `decoder_b5_fp32.engine` bleibt als Fallback im Bundle; für Rückfall die `decoder`-Zuordnung in `server\avtr-1-win\src\avtr1_renderer\artifact_configs\v1.py` ändern.
- **Mikrofon/STT-Stabilität (Build 315–319):** Video-Wiedergabe gibt das Mikrofon bei ended/pause/error/Watchdog wieder frei; Desktop wählt ein physisches PC-Mikrofon statt eines stummen virtuellen Geräts (NVIDIA Broadcast); Client und Server verwerfen zu kurze/energielose Aufnahmen und bekannte Whisper-Stille-Halluzinationen (Vielen Dank, Hohoho, Bis zum nächsten Mal). Die WAV-Prüfung wird pro Request nur einmal berechnet. Antworten werden immer als `Nora:` geloggt.
- **AMPERE_PLUS:** auf der RTX 3080 validiert, RTX 40/50-Hardwaretest steht aus. Standard bleibt sm86.
- **Dokumentation:** README.md, CLAUDE.md und diese Anleitung sind auf Build 319 (Mixed-Precision-Decoder, Mikrofon-/STT-Guards) aktualisiert; die sechs lokalen Planungsdokumente liegen unter `D:\Sources\avtr-1-win\planning\` und sind dort als Planungshistorie mit aktuellem Kopfvermerk geführt.
