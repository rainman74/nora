# AVTR-1 unter WSL2 – Installations- und Validierungsanleitung

**Stand:** 18.12.2026, **P0–P3 abgeschlossen** (Bridge, Nora-Profil, Start/Stop/Doku); P4 morgen  
**Nora-Build:** 285  
**AVTR-1-Commit:** `eb1e5a89ed7bec3debe712b090efd676b3a420bd`

Diese Anleitung wird **bei jedem Arbeitsschritt mitgeführt, validiert und aktualisiert**. Sie beschreibt den optionalen Installationspfad:

```bat
scripts\1st_install_all.cmd avtr1
```

Ohne `avtr1` bleibt `1st_install_all.cmd` unverändert. Die Hilfe gibt es mit `scripts\1st_install_all.cmd --help` bzw. `-h`.

**Nativer Windows-Pfad `avtr1-win` (getrennt vom WSL-Profil `avtr1`):**
`scripts\1st_install_all.cmd avtr1-win` bzw.
`scripts\install_avtr1_win.cmd` aktualisiert `server\avtr-1-win`, nutzt das
vorhandene gemeinsame Nora-`venv` und validiert das native **sm86**-Bundle
(`AMPERE_PLUS` bleibt als optionales Bundle für RTX 40/50 verfügbar).
Es ist kein WSL und kein HuggingFace-Token nötig; Modelle, Engines und
Plugin-DLL kommen per Git LFS aus `rainman74/avtr-1-win`. Der bestehende
`avtr1`-WSL-Pfad bleibt unverändert. `--dry-run` und `--help` werden
unterstützt.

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
| Pixi-/HF-Caches unter Nora | ✅ | `D:\Apps\nora\server\avtr-1\.cache\rattler`, `.cache\huggingface` |
| Modellverzeichnis | ✅ validiert | `AVTR1_LOCAL_STORAGE=/mnt/d/Apps/nora/models/avtr-1`; Storage-Root ist `models\avtr-1\main` |
| Modell-Download | ✅ vollständig | Nach HF-Freigabe: 2,7 GB, alle Artefakte unter `D:\Apps\nora\models\avtr-1\main` |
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

Die frühere Installation in `/home/karlheinz/avtr-1` wurde nach `server\avtr-1` verlagert; die 15-GB-Rattler- und HuggingFace-Caches wurden nach `server\avtr-1\.cache` verschoben. Die Umgebung wurde am neuen Ort mit dem Windows-Pfad neu erstellt:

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

## 4. HuggingFace-Freigabe (erledigt)

Nach Erteilung der HF-Freigabe funktionierte der Download mit dem Token. Zuvor waren 401/403 aufgetreten:

```text
403 Client Error: Forbidden
GatedRepoError: ... cannot access ... avaturn-live/avtr-1
Access ... is restricted and you are not in the authorized list.
Visit https://huggingface.co/avaturn-live/avtr-1 to ask for access.
```

Die Freigabe wurde inzwischen erteilt; der Download ist vollständig abgeschlossen (`All artifacts ready`, 2,7 GB). Der direkte Downloadbefehl bleibt für Wiederholungen:

```powershell
$env:HF_TOKEN='<token>'
$env:WSLENV='HF_TOKEN'
wsl.exe -d Ubuntu -- bash /mnt/d/Apps/nora-test/avtr1_p0_download_new.sh
```

Oder direkt in WSL (Token vorher als Umgebungsvariable setzen):

```bash
TARGET=/mnt/d/Apps/nora/server/avtr-1
export PIXI_HOME="$TARGET/.tools" XDG_CACHE_HOME="$TARGET/.cache" HF_HOME="$TARGET/.cache/huggingface"
export AVTR1_LOCAL_STORAGE=/mnt/d/Apps/nora/models/avtr-1
cd "$TARGET"
"$PIXI_HOME/bin/pixi" run python scripts/download_artifacts.py
```

`pixi run download` ist nicht direkt zu verwenden, weil es die interaktive Aufgabe `hf-login` als Dependency hat; der Downloader wird daher direkt mit `HF_TOKEN` aufgerufen.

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
- Für den Test ist `video.engine.profile` auf **`avtr1`** gestellt; SadTalker und LatentSync bleiben als Profile erhalten. Der bestehende Video-Button startet das konfigurierte Profil; am Video-Modus-/Wav2Lip-Lebenszyklus wurde nichts geändert.
- `server\app.py`: `render_avtr1()` + Engine-Weiche; nutzt **`job["reference"]`** und `reference_width/height`; der AVTR-Pfad verwendet keine Wav2Lip-/HDTR-Komponenten. SadTalker-Bedingungen wurden auf `engine == "sadtalker"` eingeengt, damit AVTR-1 nicht versehentlich den SadTalker-Fallback startet.
- Fortschritt: Bridge `/progress` wird auf Noras 20–80 %-Band abgebildet; Status/Fehler bleiben im bestehenden `VIDEO_JOBS`-Schema.
- End-to-End getestet über `POST /api/video` mit Browser-Referenz 900×636: Job `63f39dadf114` → `status: done`, 900×636, 19,2 s inklusive erstem Pipeline-Laden; ein vorheriger Warm-Job war in 11,6 s fertig.

### 5.3 P3 – Start/Stop/Doku

- `scripts\start_wsl.cmd` → PowerShell `start_wsl.ps1` → WSL `server/avtr1_bridge/start_bridge.sh`: startet die Bridge, wartet auf `/health`; getestet: 26 s bis bereit (Importe). `scripts\start_all.cmd` ruft `start_wsl.cmd` automatisch mit auf, wenn die AVTR-1-Installation vorhanden ist; `stop_all.ps1` ruft `stop_wsl.ps1` auf.
- `scripts\stop_wsl.cmd` → `stop_wsl.ps1` → `stop_bridge.sh`: beendet Bridge und Pixi-Kindprozess; Port 8798 danach frei. `scripts\stop_all.ps1` ruft `stop_wsl.ps1` ebenfalls auf.
- Optionaler Installationspfad: `scripts\1st_install_all.cmd avtr1` → `scripts\install_avtr1_wsl.cmd` → `server/avtr1_bridge/install_wsl.sh` (Git-Clone, Pixi, Download, TRT-Build nur falls nötig; idempotent). `--dry-run` für `install_avtr1_wsl.cmd` und `1st_install_all.cmd avtr1 --dry-run` validiert.
- `README.md`: WSL2 mit **Ubuntu 24.04.x LTS** (validiert 24.04.3 LTS) als Voraussetzung genannt; optionaler Aufruf `scripts\1st_install_all.cmd avtr1`, `--help`/`-h`, Start-/Stop-Befehle und AVTR-Profil sind beschrieben; Verweis auf diese Anleitung ist gesetzt.
- `AVTR1_INSTALL.md` (diese Datei) liegt im Nora-Root.

### 5.4 Optionale Installation über `1st_install_all.cmd avtr1`

Voraussetzungen (werden vom Installer **nicht** installiert):

1. **WSL2 mit Ubuntu 24.04.x LTS** (validiert auf Ubuntu 24.04.3 LTS) und funktionierendem Linux-Login.
2. **NVIDIA-GPU-Passthrough** in WSL: `wsl.exe -d Ubuntu -- nvidia-smi` muss die RTX 3080 zeigen.
3. HuggingFace-Konto mit akzeptiertem Zugriff auf das gated Repository **`avaturn-live/avtr-1`**; Token als `HF_TOKEN` in der Windows-Umgebung, in der der Installer läuft:

   ```powershell
   $env:HF_TOKEN = "<hf-token>"
   scripts\1st_install_all.cmd avtr1
   ```

4. Freier Platz für die Modelle/Engines (lokal ca. 4 GB; Download/TRT-Zwischenstände zusätzlich).

Hilfe und Trockenlauf:

```bat
scripts\1st_install_all.cmd --help
scripts\1st_install_all.cmd -h
scripts\1st_install_all.cmd avtr1 --dry-run
```

Ablauf von `1st_install_all.cmd avtr1`:

1. Normale Nora-Erstinstallation (Git LFS, `install_env`, `install_models`, Zertifikate, Firewall).
2. Optionaler Schritt `install_avtr1_wsl.cmd` → `install_avtr1_wsl.ps1` → WSL `install_wsl.sh`:
   - prüft WSL/GPU, klont `avaturn-live/avtr-1` nach `%NORA_ROOT%\server\avtr-1` (falls nicht vorhanden);
   - installiert das Linux-`pixi`-Binary nach `server\avtr-1\.tools\bin\pixi` (falls nicht vorhanden);
   - erstellt die Linux-Umgebung mit `PIXI_HOME`, `XDG_CACHE_HOME` und `HF_HOME` **unterhalb von `server\avtr-1`**;
   - lädt die Modelle mit `HF_TOKEN` direkt per `scripts/download_artifacts.py` nach `%NORA_ROOT%\models\avtr-1`;
   - prüft die 7 Engine-Dateien und baut fehlende TensorRT-Engines mit `pixi run build-trt-engines`.
   - prüft alle Engine-Dateien auf Existenz/Größe und lädt anschließend die echte AVTR-1-Pipeline (`Pipeline.from_artifacts(...)`) als Smoke-Test; ein fehlerhaftes/inkompatibles Engine-Format führt hier zum Abbruch.
3. Bereits vorhandene Repos/Umgebungen/Dateien werden nicht überschrieben; der Schritt ist wiederholbar.
4. Der Aufruf ohne `avtr1` bleibt die normale Nora-Installation.

Validierungstest der Installationslogik: Der Test wird isoliert unter `D:\Apps\nora-test` mit gefakten Windows-/WSL-Aufrufen ausgeführt (siehe Testprotokoll); es werden dabei keine Dateien außerhalb von `D:\Apps\nora-test` verändert und keine echte WSL-Umgebung installiert/gestartet.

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

## 6. Noch offen (P4 – morgen)

- **P4 – Messung und Abnahme:** Testmatrix mit gleichem Audio und mindestens PC-/Handy-Viewports (z. B. 1280×800, 900×636, 390×844); Qualität, Zeit bis erstes Frame, Gesamtrenderzeit, Echtzeitfaktor, Peak-VRAM, drei Jobs nacheinander.
- Native `out_size`-Werte jenseits 900×636 (z. B. Hochformat) sind noch nicht vermessen; 1280×720-Contain/Crop-Fallback ist bewusst offen, solange der native Pfad funktioniert.
- Die Lizenzübersicht in `licenses/README.md` ist um AVTR-1/pixi ergänzt; die Dateien liegen unter `licenses\upstream\...`.
- Die alten Quellen unter `/home/karlheinz/avtr-1` und `/home/karlheinz/.pixi` wurden entfernt; die aktuell genutzten Pfade liegen unter `D:\Apps\nora\server\avtr-1` bzw. `D:\Apps\nora\models\avtr-1`.
