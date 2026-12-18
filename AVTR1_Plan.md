# AVTR-1 als weiteres Video-Profil neben SadTalker und LatentSync

**Status:** WSL2-Pfad abgeschlossen und installierbar (Build 275; Installer/Doku/Engine-Validierung Build 285/286; Android-Echo-Guard Build 287–289; Fortschritt `none` Build 290). **P4-Messmatrix nur teilweise erhoben** – siehe Abschnitt 8.  
**Stand:** Build 290 (18.12.2026), Build-Commit `fef9a85`; spätere Doku-Commits folgen.  
**Windows-native Nachfolgeplanung:** [AVTR1_Windows-Nativ-Plan.md](AVTR1_Windows-Nativ-Plan.md); öffentliches Vorbereitungs-Repo <https://github.com/rainman74/avtr-1-win> (initialer Spiegel von `rainman74/avtr-1-custom`, `main` `eb1e5a8`).  
**Ziel:** AVTR-1 als **weiteres Video-Engine-Profil neben SadTalker und LatentSync** in Nora integrieren. Es wird über den bestehenden **Video-Button** aktiviert – genauso wie SadTalker. **Solange der Video-Modus aktiv ist (bis zum zweiten Klick auf den Video-Button), bleibt der Wav2Lip-/HDTR-Pfad ausgeschaltet**; jede neue Antwort in dieser Zeit wird mit AVTR-1 gerendert. Erst wenn der Video-Button ein zweites Mal gedrückt und der Video-Modus damit ausgeschaltet wird, wird Wav2Lip/HDTR wieder aktiviert. Wav2Lip/HDTR wird nicht entfernt; am bestehenden Video-Modus-Mechanismus wird nichts geändert.

---

## 0. Kurzantwort: Ist das machbar?

**Ja.** AVTR-1 ist auf der RTX 3080 mit 10 GB VRAM machbar. **WSL2 war der erste, inzwischen validierte und produktiv genutzte Weg** (Build 274/275); die Abschnitte 0–7 dokumentieren diese Umsetzung und ihre Historie. **Aktueller Zielpfad ist die Windows-native Portierung `avtr1-win`** ohne WSL2 zur Laufzeit; siehe Abschnitt 8 und [AVTR1_Windows-Nativ-Plan.md](AVTR1_Windows-Nativ-Plan.md).

**Rolle von AVTR-1:** AVTR-1 bringt die Lippenbewegung, die Kopfbewegung und die Avatar-Renderer-Pipeline selbst mit. Solange der Video-Modus mit AVTR-1 aktiv ist, werden **weder Wav2Lip noch HDTR** aufgerufen; der Canvas zeigt den Video-Avatar und bleibt bis zur nächsten Antwort in diesem Modus. Der bestehende Wav2Lip-/HDTR-Pfad bleibt vollständig erhalten und wird erst durch Ausschalten des Video-Modus (zweiter Klick auf den Video-Button) wieder aktiviert – identisch zum SadTalker-Verhalten.

DiePipeline kann so aussehen:

```text
Browser
  → Nora (Windows, server/app.py)
  → Video-Profil „avtr1“
  → HTTP 127.0.0.1:8798
  → AVTR-1-Bridge-Server in WSL2/Ubuntu
  → AVTR-1 Pipeline / TensorRT
  → schreibt MP4 auf das gemeinsame Windows-Laufwerk (/mnt/d/Apps/nora/videos/...)
  → Nora übernimmt das fertige MP4 in den bestehenden Video-Pfad
```

**Wichtig:** AVTR-1s mitgelieferter FastAPI-Server ist ein **Chunk-Streaming-Endpunkt** (`/process-audio-v3`, 5-Frame-Chunks), kein fertiger „WAV rein, MP4 raus“-Dienst wie SadTalkers `/generate`. Deshalb braucht es eine kleine, dauerhaft laufende **AVTR-1-Bridge in WSL**, die die AVTR-1-Pipeline einmal lädt und für Nora einen `/generate`-Endpunkt wie bei SadTalker anbietet. Die Bridge ist der einzige neue Server; AVTR-1 selbst bleibt unverändert.

---

## 1. Vorgaben und Abgrenzung

- AVTR-1 ist ein **zusätzliches Video-Engine-Profil** neben SadTalker und LatentSync.
- AVTR-1 wird über den **vorhandenen Video-Button** aktiviert (Video-Job wie bei SadTalker), nicht über einen dauerhaft laufenden Mikrofon-Livepfad.
- Das bestehende `config/nora.json`-Schema mit `video.engine.profile` und `video.engine.profiles` bleibt erhalten.
- Die bestehende Videoaufbereitung (Enhancer, finale Skalierung, H.264-Encoding, Video-UI, `/video/{name}`) bleibt unverändert.
- Wav2Lip/HDTR werden **nicht gelöscht und nicht dauerhaft deaktiviert**. Während der Video-Modus aktiv ist (also auch zwischen zwei Antworten), bleiben sie ausgeschaltet; erst der zweite Klick auf den Video-Button aktiviert sie wieder. Das ist dasselbe Verhalten wie beim SadTalker-Profil. Ein AVTR-1-Video-Job darf Wav2Lip/HDTR nicht aufrufen.
- Kein neuer Cloud-Zwang: AVTR-1 läuft lokal in WSL2; nur der einmalige Download der Gewichte und die TensorRT-Engine-Erzeugung brauchen Netz.
- Sicherheits-Härtung bleibt wie beschlossen nachrangig (LAN-only).

---

## 2. Voraussetzungen in WSL2

1. **WSL2-Distribution:** vorhandenes Ubuntu; NVIDIA-GPU muss durchgereicht sein (`nvidia-smi` in WSL, `torch.cuda.is_available()`).
2. **Windows-Treiber:** aktueller NVIDIA-Treiber auf Windows; in WSL kein eigener Windows-Treiber.
3. **CUDA 12.x + TensorRT 10.x:** AVTR-1 setzt diese Versionen voraus – nicht die CUDA-13-Umgebung des Windows-Nora.
4. **`pixi`** in WSL installieren.
5. **AVTR-1-Repo unter Windows:** `D:\Apps\nora\server\avtr-1` (allgemein `%NORA_ROOT%\server\avtr-1`, aus WSL `/mnt/d/Apps/nora/server/avtr-1`). WSL2 ist nur Runtime; Quelle, `.pixi`-Umgebung, Caches und Modelle liegen unter dem Nora-Ordner. Linux-`pixi`-Binary unter `server\avtr-1\.tools\bin\pixi`.
6. **Gewichte und Modelle:** Alle AVTR-1-Modelle, Engines und Artefakte liegen unter **`D:\Apps\nora\models\avtr-1`** = **`%APPPATH%\nora\models\avtr-1`**. Die WSL-Installation lädt sie von dort über `AVTR1_LOCAL_STORAGE=/mnt/d/Apps/nora/models/avtr-1`. Der Windows-Pfad wird nicht hart in WSL-Skripte geschrieben, sondern beim Start aus dem Nora-Installationsverzeichnis abgeleitet und mit `wslpath -u` übergeben. Für den einmaligen Download ist ein HuggingFace-Konto mit akzeptiertem Zugriff auf das gated Repository `avaturn-live/avtr-1` erforderlich (`pixi run hf-login`).
7. **TRT-Engines:** `pixi run build-trt-engines` (AVTR-1, Renderer, HuBERT). Das ist ein einmaliger, möglicherweise längerer Build.
8. **Gemeinsamer Pfad:** `/mnt/d/Apps/nora/videos` ist aus Windows (`D:\Apps\nora\videos`) und WSL erreichbar. Pfadübersetzung muss explizit in der Bridge passieren (`wslpath -u` / `wslpath -w`).
9. **Testaudio:** Nora-WAVs sind 22,05 kHz; AVTR-1s Offline-Pipeline akzeptiert beliebige Audiodateien und resampelt auf 16 kHz mono – Bridge muss also nicht extra vorresampeln, sollte es aber testen.

### 2.1 WSL-Start und Stop wie start_all/stop_all

Die AVTR-1-WSL-Seite bekommt eigene, idempotente Einstiegsskripte neben `scripts\start_all.cmd` und `scripts\stop_all.cmd`:

- **`scripts\start_wsl.cmd`**: startet die konfigurierte WSL-Distribution (falls gestoppt), startet die AVTR-1-Bridge, wartet auf `http://127.0.0.1:8798/health` und meldet Fehler mit Exitcode.
- **`scripts\stop_wsl.cmd`**: beendet die AVTR-1-Bridge sauber über ihre PID und gibt die GPU frei; andere Dienste in der WSL-Distribution werden nicht abgeschossen. Die Distribution darf von WSL automatisch beendet werden, wenn kein Prozess mehr läuft.

Die Skripte sind getrennt nutzbar und können später aus `start_all.cmd` / `stop_all.cmd` aufgerufen werden. Sie ersetzen diese nicht und ändern deren bisheriges Verhalten nicht. Der Name der WSL-Distribution kommt aus der AVTR-1-Konfiguration.

### 2.2 Installationsanleitung: bei jedem Schritt mitführen

**Die Installationsanleitung wird bei jedem Arbeitsschritt mitgeführt, validiert und aktualisiert.** Dafür entsteht eine eigene Datei (z. B. `AVTR1_INSTALL.md`) mit:

- exakten WSL-2-Befehlen und Voraussetzungen,
- erwarteter Ausgabe und Prüfbefehlen (`nvidia-smi`, GPU-Test, `pixi run download`, Engine-Build, Healthcheck),
- was bereits auf diesem PC validiert wurde und was noch offen ist,
- Fehlerbehebung, Wiederaufnahme/Idempotenz und Deinstallation.

Die Anleitung wird so aufgebaut, dass sie später als optionaler Pfad in `1st_install_all.cmd` eingebunden werden kann:

```bat
1st_install_all.cmd avtr-1
```

Der Zusatz `avtr-1` führt nach der normalen Nora-Installation die WSL-/AVTR-1-Installation aus (inklusive Download, TensorRT-Build und Validierung); ohne Argument bleibt der bisherige Ablauf unverändert. Der Installer muss wiederholbar sein und bereits installierte Schritte überspringen.

### 2.3 Modellverzeichnis dynamisch nach WSL2

Die Modelle gehören **nicht** in das WSL-Home oder in das AVTR-Repo, sondern unter das Nora-Modellverzeichnis:

```text
Windows: D:\Apps\nora\models\avtr-1
allgemein: %APPPATH%\nora\models\avtr-1
WSL:     /mnt/d/Apps/nora/models/avtr-1
```

`scripts\start_wsl.cmd` und `scripts\install_avtr1_wsl.cmd` ermitteln das Nora-Root relativ zum Skriptort (`%~dp0..`), bilden daraus `%NORA_ROOT%\models\avtr-1` und konvertieren es mit `wslpath -u`. Dieses Ergebnis wird als `AVTR1_LOCAL_STORAGE` an WSL/pixi/Bridge übergeben. Damit funktioniert der Aufruf auch, wenn Nora nicht auf `D:` oder nicht unter `D:\Apps\nora` liegt (z. B. `E:\Tools\nora`). Es wird kein fester Laufwerksbuchstabe und kein fester Benutzerpfad in die WSL-Konfiguration geschrieben.

Die Anleitung prüft nach jedem Download, dass die erwarteten Dateien tatsächlich im Windows-Verzeichnis `models\avtr-1` landen und nicht in `~/.cache` oder im Repo.

### 2.4 Auch Repo, venv und Caches liegen unter Nora

Die AVTR-1-Installation wird vollständig im Nora-Ordner gehalten; WSL2 dient nur als Linux-Laufzeit:

```text
D:\Apps\nora\server\avtr-1\             AVTR-1-Quellcode + .git
D:\Apps\nora\server\avtr-1\.pixi\       Linux-Umgebung (envs\default)
D:\Apps\nora\server\avtr-1\.tools\bin\  Linux-pixi-Binary
D:\Apps\nora\server\avtr-1\.cache\      pixi-/HuggingFace-Caches
D:\Apps\nora\models\avtr-1\main\        Modellgewichte + TensorRT-Engines
```

Unter WSL sind dieselben Pfade unter `/mnt/d/Apps/nora/...` sichtbar; es werden keine AVTR-1-Quellen, venvs oder Modellgewichte im WSL-Home benötigt. Die Skripte setzen `PIXI_HOME`, `XDG_CACHE_HOME`, `HF_HOME` und `AVTR1_LOCAL_STORAGE` passend. `/mnt/d` ist DrvFs; der Start kann dadurch etwas langsamer sein als von ext4, die GPU-Inferenz selbst ist davon nicht betroffen. Das wird in P0 gemessen.

---

## 3. Die AVTR-1-Bridge in WSL

### 3.1 Aufgabe

Eine kleine Python/FastAPI-Anwendung (oder HTTP-Server) in WSL, die AVTR-1 nicht pro Auftrag neu startet, sondern die Pipeline einmal lädt und dann Jobs aus Nora annimmt. Sie ist das Pendant zu `server/sadtalker_worker.py`, nur unter Linux.

### 3.2 Endpunkte

| Endpunkt | Zweck |
|---|---|
| `GET /health` | `{ok, ready, device, avatars, backgrounds}`; GPU/CUDA-Check |
| `GET /avatars` | verfügbare AVTR-1-Avatare und Hintergründe |
| `POST /generate` | Auftrag: `{wav, outdir, avatar_id, bg_id, optional reference, render options}` → `{ok, video, seconds}` |
| optional `GET /progress?id=...` | echter Fortschritt 0–100 während des Renders |

`/generate` arbeitet blockierend wie SadTalkers `/generate` und liefert einen **Windows-Pfad** (`D:\Apps\nora\videos\...mp4`) zurück. Intern übersetzt die Bridge `/mnt/d/...` ↔ `D:\...`.

### 3.3 Verarbeitung in der Bridge

Die Bridge übernimmt die Logik aus `scripts/generate_offline.py`, lädt aber `Pipeline.from_artifacts(...)` nur einmal:

1. WAV aus Nora einlesen (`soundfile`, Mono, 16 kHz, `soxr`).
2. Speech- und Listen-Spuren anlegen; im ersten Profil ist `listen` Stille.
3. Chunks mit `window = (chunk_size + future_size) * frame_len + audio_shift` und `step = chunk_size * frame_len` schneiden.
4. Für jeden Chunk `pipeline.process_chunk(avatar, chunk, state, options)` mit `RenderOptions(pixel_format="yuv_i420", bg_id=..., stream_frames=True)`.
5. Frames über `imageio_ffmpeg.write_frames` (libx264, 25 fps, Audio-Mix) in ein MP4 schreiben.
6. Fortschritt nach jedem Chunk aktualisieren; `seconds` messen.
7. Bei Fehlern klare JSON-Fehlerantwort und GPU/State zurücksetzen.

**Threading:** Nur ein Renderauftrag gleichzeitig (`Lock`); WAV/State sind pro Job lokal. Der Zustand wird nur innerhalb eines Jobs weitergereicht, nicht zwischen Jobs.

### 3.4 AVTR-1-API: wichtig für die Einordnung

AVTR-1s eigener Server (`python -m avtr1_renderer.api.app`) erwartet pro Request vier Audio-Chunks (Int16 PCM 16 kHz) plus optional einen Safetensors-State und liefert Frames + neuen State zurück. Das ist für eine **Live-Verbindung** gedacht, nicht für Noras vorhandenen `/api/video`-Renderpfad. Die Bridge kapselt genau diesen Unterschied; sie ist einfacher als eine Änderung von AVTR-1 selbst.

---

## 4. Integration in Nora

### 4.1 Neues Konfigurationsprofil

Beispiel für `config/nora.json` (endgültige Namen beim Implementieren festlegen):

```json
"avtr1": {
  "type": "avtr1",
  "url": "http://127.0.0.1:8798",
  "avatar_id": "nora",
  "bg_id": "plain_white",
  "prewarm": false,
  "keep_alive_s": 0,
  "timeout_s": 300,
  "wsl_distro": "Ubuntu",
  "bridge_script": "/mnt/d/Apps/nora/avtr1_bridge/server.py"
}
```

- Port **8798** ist frei neben 8790 (Lipsync), 8792 (SadTalker), 8794 (LatentSync), 8796 (Whisper).
- `prewarm: false` als Standard, weil AVTR-1 VRAM belegt und nicht parallel zu Wav2Lip laufen darf.
- `keep_alive_s: 0` = AVTR-Bridge nach dem Render beenden/VRAM freigeben. Diese Bridge Einstellung ändert nichts am bestehenden Video-Modus oder Wav2Lip-Lebenszyklus.

### 4.2 Neuer Renderer in `server/app.py`

Neue Funktion, z. B. `render_avtr1(job_id, wav_path, outdir, profile)`:

1. Bridge starten, falls `http://127.0.0.1:8798/health` nicht bereit ist.
2. WAV-/Ausgabepfade für WSL übersetzen (`/mnt/d/...`), Auftrag an `/generate` senden.
3. Fortschritt von `/progress` in `VIDEO_JOBS[job_id]["progress"]` spiegeln (20–80 %, wie bei SadTalker).
4. Rückgeliefertes MP4 als `candidate` an den bestehenden Video-Worker geben.
5. Timeout behandeln: Bridge-Prozess beenden, Job auf Fehler setzen, GPU freigeben.

Im bestehenden `video_worker` wird die Engine-Weiche erweitert:

```text
latentsync  → render_latentsync(...)
avtr1       → render_avtr1(...)
sadtalker   → bisheriger Pfad
```

**Wichtig:** Die jetzigen SadTalker-Bedingungen (`engine != "latentsync"`) müssen auf `engine == "sadtalker"` eingeengt werden, sonst würde ein AVTR-1-Job versehentlich SadTalker oder dessen CLI-Fallback starten.

### 4.3 GPU- und Lebenszyklus-Regeln

- Vor jedem AVTR-1-Job: `stop_lipsync_worker()` wie bei SadTalker; optional auch SadTalker/LatentSync-Prozesse stoppen, falls sie GPU belegen.
- AVTR-1 wird über den Video-Button aktiviert; `render_avtr1()` springt direkt in die AVTR-Bridge und ruft **keinen** Wav2Lip-/HDTR-Schritt auf.
- Der bestehende Video-Modus-Schalter (`STATE.videoMode` im Client und der bisherige Server-/Worker-Lebenszyklus) bleibt unverändert. Während `videoMode` aktiv ist, bleibt Wav2Lip/HDTR ausgeschaltet; erst der zweite Klick auf den Video-Button schaltet den Video-Modus aus und aktiviert Wav2Lip/HDTR wieder. Es gibt keine zusätzliche Sonderlogik für AVTR-1.
- Nach dem Render im aktiven Video-Modus bleibt der Video-Avatar im Canvas, bis die nächste Antwort kommt; AVTR-1 rendert dann die nächste Antwort. Die AVTR-Bridge kann ihre GPU-Ressourcen nach dem Render freigeben (bei `keep_alive_s: 0`), ohne den Video-Modus zu beenden.
- Kein paralleler SadTalker-/LatentSync-/AVTR-1-Render; `VIDEO_LOCK` bleibt die äußere Sperre.
- WSL-Distribution darf nach dem Render weiterlaufen; nur der GPU-Prozess wird beendet.

### 4.4 Windows-/WSL-Start und Stop

Geplante Skripte:

- `scripts/avtr1_wsl_start.ps1` → `wsl.exe -d Ubuntu -- bash -lc "cd ... && pixi run ... server.py ..."` als Hintergrundprozess.
- `scripts/avtr1_wsl_stop.ps1` → Prozess über PID-Datei beenden (`pkill -f avtr1_bridge` nur in der konfigurierten Distro).
- `scripts/start_all.ps1` / `start_all.cmd`: optionaler Aufruf des Startskripts nur bei `prewarm: true`.
- `scripts/stop_all.ps1`: ergänzt um AVTR-1-Bridge-Stopp.
- Logs: `logs/avtr1.out` / `logs/avtr1.err` in Windows (Bridge schreibt in die gemeinsame WSL-Pfaddatei), plus `logs/avtr1.pid`.

### 4.5 Referenzbilder und Avatare

**Produktiv wird immer das aktuelle Browser-Referenzbild verwendet – genau wie bei SadTalker.** Nora schickt mit jedem Video-Job `job.reference` als PNG des aktuellen Canvas-Ausschnitts; dieser Ausschnitt ist je nach Gerät/Viewport unterschiedlich groß und hat ein anderes Seitenverhältnis. Ein festes `nora.png`/`avatar_id` ist nur der P0-Testfall und **nicht** der spätere Video-Pfad.

Der Ablauf pro Job muss deshalb sein:

1. `render_avtr1()` nimmt **`reference_path` aus `job["reference"]`** (plus bereits vorhandene `reference_width`/`reference_height`) – niemals einen festen Profil-Avatar, außer als ausdrücklichen Test-Fallback.
2. Die Bridge bekommt Referenzbild und dessen Maße. Sie erzeugt daraus ein **1280×720 großes AVTR-Eingabebild ohne Verzerrung**: das Browserbild wird proportional in 1280×720 eingepasst („contain“), die freien Ränder werden mit weich auslaufendem/unscharfem Hintergrund ergänzt (wie beim korrigierten P0-Test). Die Einpass-Rechteckkoordinaten werden gespeichert.
3. AVTR-1 lädt für dieses Bild per `AvatarLoader.load(preprocessed_portrait, avatar_id=...)` einen Avatar **zur Laufzeit** (Cache nach Bild-Hash; kein Pipeline-Neustart, kein Modell-Neuladen). Die Pipeline-Registry aus dem Start ist nur für mitgelieferte Test-Avatare nötig.
4. Nach dem Render ist das AVTR-Video 1280×720 inklusive der ergänzten Ränder. Nora schneidet das Video auf das **Einpass-Rechteck bzw. das ursprüngliche Viewport-Seitenverhältnis** zurück und skaliert es anschließend wie das SadTalker-Video auf die vorhandenen Zielmaße (`_video_target_dims(job)`). Damit ist das Ergebnis wieder deckungsgleich mit dem aktuellen Canvas-Ausschnitt, unabhängig von Handy-/PC-Viewport.
5. Die bestehende SadTalker-Logik (`job["reference"]`, `reference_width/height`, Zielmaße, finales Encoding) bleibt die Referenz für Größen und Seitenverhältnis. Der AVTR-Pfad darf nicht feste 1280×720-Videos an den Browser ausliefern und auch kein quadratisches Bild ungeprüft übernehmen.

**P0-Hinweis:** Beim P0-Test war ein festes `nora.png` als 1280×720-Porträt nötig, weil AVTR-1 quadratische Bilder ohne Seitenverhältnis-Schutz verzerrt. Das ist ein Vorverarbeitungsschritt, der später pro Browser-Referenz in der Bridge läuft; er ersetzt nicht die dynamische Referenz.

**Auflösung – neuer P0-Befund (direkter 900×636-Test):** `Pipeline.from_artifacts(out_size=(H, W))` ist im Code konfigurierbar; Default ist `(H=720, W=1280)`. Ein direktes Browser-Referenzbild **900×636** wurde mit `out_size=(636, 900)` **ohne Vorher-Zuschneiden** getestet: 195 Frames / 7,8 s MP4, 7,06 s Renderzeit, ~174 ms/Chunk, GPU-Peak 5.464 MiB. Das Video hat exakt 900×636 und das Gesicht ist unverzerrt. `AvatarLoader` und die Engine-Komponenten unterstützen also offenbar neben 720p auch andere `out_size`-Werte. **Bevorzugter Produktionsweg:** `out_size` passend zur jeweiligen Browser-Referenz setzen; bei gleichem Viewport bleibt die geladene Pipeline (gleiche Größe) erhalten, bei geänderter Größe wird die Pipeline mit dem neuen `out_size` neu geladen (ca. 10 s Ladezeit) oder auf den 1280×720-Contain/Crop-Fallback gewechselt. Ein festes Zuschneiden auf 1280×720 ist damit nicht mehr erforderlich, wenn die native Referenzgröße funktioniert. Das wird in P1 als Größen-Cache umgesetzt und in P4 über PC-/Handyformate geprüft.

**Hintergrund / Alpha-Fallstrick:** Der Browser-Canvas liefert PNG mit Alpha-Kanal, obwohl alle Pixel opak sind (Alpha 255). AVTR-1 prüft nur die Kanalzahl: 4 Kanäle → `no_matting=false`, Avatar wird über Grau + MODNet auf den Profil-Hintergrund (`plain_white`) komponiert → der eigentliche Canvas-Hintergrund verschwindet (weiß). Deshalb muss die Bridge **opake RGBA-Referenzen vor AVTR auf RGB reduzieren** (Alpha entfernen); dann ist `no_matting=true`, der Original-Hintergrund bleibt erhalten. Getestet: RGB-Referenz → Original-Beige-Hintergrund im Video wieder vorhanden. Bei echten transparenten PNGs bleibt der bisherige Matting-Pfad mit konfiguriertem Hintergrund.

---

## 5. Arbeitspakete und Reihenfolge

### P0 – WSL2-Proof (zuerst, ca. 1–3 h plus Downloads/Build)

- [x] `wsl.exe -d Ubuntu` starten, `nvidia-smi` und PyTorch-CUDA in WSL prüfen.
- [x] AVTR-1-Repo nach `server\avtr-1` klonen, Linux-`pixi` dort installieren, `.pixi`-Umgebung und Caches unter `server\avtr-1` erzeugen, `pixi run download`, TRT-Engines bauen.
- [x] Vor Download und Engine-Build `AVTR1_LOCAL_STORAGE` auf das dynamisch ermittelte Windows-Modellverzeichnis setzen (`%APPPATH%\nora\models\avtr-1` → `/mnt/...`) und prüfen, dass alle Modelle/Engines wirklich dort landen.
- [x] `pixi run generate_offline --speech /mnt/d/Apps/nora/videos/fe10956e358c.wav --avatar ... --bg ...` testen.
- [x] Messen: Renderdauer für 7,7 s Audio, Peak-VRAM, Zeit bis zum ersten Frame, ob 10 GB reichen.
- [x] Testen, ob `avatar_base.png` als zusätzlicher Avatar in `reference_frames` funktioniert.
- [x] Testen, ob der Bridgeansatz über `127.0.0.1:8798` aus Windows erreichbar ist.
- [x] Jeden validierten P0-Schritt und jede Abweichung sofort in `AVTR1_INSTALL.md` nachziehen.
- [x] P0-Ergebnis mit exakten Versionen (WSL, Treiber, CUDA, TensorRT, `pixi`, AVTR-1-Commit) dokumentieren.

**Abbruchkriterium:** Wenn AVTR-1 auf der RTX 3080 mit 10 GB nicht stabil läuft oder kein brauchbares Ergebnis für Noras Referenz liefert, wird das Profil nicht fest verdrahtet.

### P1 – AVTR-1-Bridge in WSL

- [x] `server\avtr1_bridge\server.py` mit `/health`, `/avatars`, `/generate`, `/progress` (Windows-Aufruf getestet).
- [x] Modelle/Pipeline einmal laden; ein Lock; Avatar-Cache; kein Modell-Neuladen bei gleichem `out_size`/Bild.
- [x] Pro Job `reference` akzeptieren. **Bevorzugt:** `out_size=(reference_height, reference_width)` nativ setzen; bei geänderter Größe Pipeline mit neuem `out_size` neu laden (eine Pipeline/ein Größen-Cache; ca. 10 s). Referenz mit Alpha 255 auf RGB reduzieren, damit der Original-Hintergrund erhalten bleibt. Bei echtem Alpha weiterhin Matting mit passendem `bg_id`.
- [ ] Fallback, falls eine native Referenzgröße nicht stabil läuft: Browserbild proportional in 1280×720 einpassen (contain, keine Verzerrung), Einpass-Rechteck zurückgeben, Video danach auf das Einpass-Rechteck/Viewport-Seitenverhältnis zuschneiden.
- [x] WAV→16 kHz, Chunking, `Pipeline.process_chunk`, `imageio_ffmpeg`, Audio-Mux.
- [x] Windows-/WSL-Pfadübersetzung; typisierte Fehler; Aufräumen bei Timeout.
- [x] Test aus Windows: `/health` → 200, `/generate` mit 900×636-Referenz → 195 Frames, 6,85 s Render, 18,49 s inkl. Pipeline-/Avatar-Laden, exakt 900×636.

### P2 – Nora-Profil

- [x] `config/nora.json`: Profil `avtr1` eingetragen und für den Test aktiv (`video.engine.profile: avtr1`); SadTalker/LatentSync bleiben als Profile wählbar. Der Video-Button aktiviert das konfigurierte Video-Profil; solange Video aktiv ist, bleibt Wav2Lip/HDTR ausgeschaltet.
- [x] `render_avtr1()` und Engine-Weiche in `server/app.py`; bestehende SadTalker-Bedingungen auf `engine == "sadtalker"` eingeengt.
- [x] `render_avtr1()` verwendet **`job["reference"]` (Browser-Canvas-Ausschnitt)** und `reference_width`/`reference_height` wie der SadTalker-Pfad; kein fester Avatar, keine festen 1280×720-Ausgabedateien. Native Referenzgröße (`out_size=(reference_height, reference_width)`) wird verwendet.
- [x] Native AVTR-Ausgabe hat die Zielgröße der Referenz; die bestehende `_encode_final_video`/`_video_target_dims`-Logik erhält das Video deckungsgleich. Ein separater Zuschnitt ist auf dem funktionierenden nativen Pfad nicht nötig; der 1280×720-Contain/Crop-Fallback bleibt nur offene Reserve.
- [x] Fortschritt (Bridge `/progress` → VIDEO_JOBS 20–80 %) und Fehlerbehandlung in `VIDEO_JOBS`; `speaking/rendering/done`-Status bleibt identisch.
- [x] Keine Änderung am bestehenden Video-Modus-/Wav2Lip-Lebenszyklus: Solange der Video-Modus aktiv ist, bleibt Wav2Lip/HDTR ausgeschaltet; erst der zweite Klick auf den Video-Button schaltet den Video-Modus aus. Verhalten 1:1 wie SadTalker.
- [x] Geprüft: Ein AVTR-1-Video-Job ruft keinen Wav2Lip-/HDTR-Schritt auf und ist nicht von T9-HDTR-Batching abhängig.
- [x] UI: Profil ist konfigurationsgetrieben; keine neue UI nötig.

### P3 – Start/Stop/Doku

- [x] `scripts\start_wsl.cmd` / `scripts\stop_wsl.cmd` (Start/Stop der AVTR-1-Bridge, Health-Wait, PID, Logdateien) implementiert und getestet; `stop_all.ps1` ruft den WSL-Stop ebenfalls auf.
- [x] `scripts\install_avtr1_wsl.cmd` als optionaler Pfad `1st_install_all.cmd avtr-1`; bestehender Ablauf ohne Argument bleibt unverändert; `--dry-run` beider Pfade validiert.
- [x] `AVTR1_INSTALL.md` mit validierten Befehlen, erwarteten Ausgaben und Fehlerbehebung aktualisiert (liegt im Nora-Root).
- [x] **README.md:** AVTR-1 setzt **WSL2 mit Ubuntu 24.04.x LTS** voraus (validiert auf Ubuntu 24.04.3 LTS); der optionale Aufruf `scripts\1st_install_all.cmd avtr1` ist dokumentiert und auf `AVTR1_INSTALL.md` verlinkt. Aktivierung als Video-Profil per JSON/Video-Button; keine Änderung am Wav2Lip-/HDTR- oder SadTalker-Verhalten.
- [x] Lizenzdateien kopiert nach `licenses\upstream\avaturn-live-avtr-1\` (LICENSE, LICENSE-MODEL, LICENSE-RENDERER, LICENSE-STREAMER, PATENTS, THIRD-PARTY-NOTICES) und `licenses\upstream\pixi\` (pixi BSD-3-LICENSE + env-share-licenses); Hinweis/Übersicht in `licenses/README.md` ergänzt.
- [x] Lizenzhinweise: AVTR-1 Renderer/Streamer = PolyForm Noncommercial; AVTR-1-Gewichte = AVTR-1 Community License; InsightFace noncommercial.
- [x] Hinweis: Windows-Nora und WSL-CUDA 12/TRT10 sind getrennte Umgebungen; kein Eingriff in die Windows-CUDA-13-Installation.

### P4 – Messung und Abnahme (WSL-Baseline teilweise validiert; Messmatrix offen)

**Stand Build 290:** Validierte WSL-Baseline: API-Job 900×636 warm ca. 11,6 s, kalt ca. 19,2 s inkl. Pipeline-Laden; Offline-Test `maria`/`plain_white` 7,70 s Audio → 195 Frames / 7,8 s, Render 7,06 s (direkte 900×636-Referenz), GPU-Peak ca. 5,4–5,8 GB. Die vollständige PC-/Handy-Viewport-Matrix (u. a. 1280×800, 390×844) und die neue Windows-native Messreihe bleiben offen.

Testmatrix mit gleichem Audio (z. B. 7,7 s) und mindestens **PC- und Handy-Viewport / unterschiedlichen Referenz-Seitenverhältnissen** (z. B. 1280×800, 900×636, 390×844):

| Metrik | SadTalker heute | LatentSync | AVTR-1 |
|---|---:|---:|---:|
| Zeit bis erstes Frame | ? | ? | ? |
| Gesamtrenderzeit | 156,6 s | messen | messen |
| Echtzeitfaktor | ~0,05× | ? | Ziel ≥ ~1× |
| Peak-VRAM | ? | ? | ? |
| Qualität Lippen/Kopf | Referenz | ? | ? |
| 3 Jobs nacheinander stabil | ? | ? | ? |
| Referenzbild dynamisch je Job (PC + Handy) | ✅ | ? | Ziel: jede Referenz einpassen, Avatar wechselt ohne Neustart |
| Kein Verzerren/Abschneiden des aktuellen Canvas | ✅ | ? | 900×636 nativ getestet: 7,06 s Render, 5.464 MiB Peak, Originalhintergrund nach RGB-Konvertierung erhalten |

**Akzeptanz für das Profil:**

- 7,7-s-Audio auf der RTX 3080 in unter ~30 s (Ziel: nahe Echtzeit) – keine 2–3 Minuten.
- Peak-VRAM innerhalb 10 GB, kein OOM mit gestopptem Wav2Lip.
- Bridge lädt Modelle nur einmal; ein zweiter Job ist deutlich schneller als der erste.
- Sauberer Rückfall auf SadTalker bei AVTR-Fehler oder Timeout möglich.
- Bestehende SadTalker-/LatentSync-Profile funktionieren unverändert.

---

## 6. Risiken und offene Punkte

1. **Kein fertiger Datei-Endpunkt:** eingebauter AVTR-Server ist Chunk-Streaming; Bridge ist nötig, aber überschaubar.
2. **WSL2-GPU-Performance:** RTX 3080 unter WSL kann etwas langsamer sein als nativ; README-Benchmarks sind native Linux/RTX-Werte. Erst messen.
3. **10 GB VRAM:** AVTR-1 plus TensorRT-Engines müssen passen; Wav2Lip muss vorher beendet sein. Bridge darf nicht parallel warmgehalten werden, solange das VRAM nicht belegt werden kann.
4. **Referenzbild/Kompatibilität:** geklärt – Noras aktuelles Browserbild (`job.reference`) wird pro Job übernommen; direkte 900×636-Referenz nativ validiert.
5. **Audio-/Framegröße:** AVTR liefert 25 fps und sein eigenes Ausgabeformat; Noras bestehende Skalierung auf 900 px und ihr Audio-Mux müssen getestet werden.
6. **Download/Build:** Gewichte und TRT-Engines können groß sein; `pixi run download` braucht ggf. HuggingFace-Login. Einmalig, nicht pro Job.
10. **P0-Ergebnis:** HF-Freigabe erteilt, Download vollständig (2,7 GB), TensorRT-Engines gebaut (Modellordner 3,8 GB). Offline-Test mit `maria`/`plain_white`: 7,70 s Audio → 195 Frames / 7,8 s MP4. Kalter Erstlauf 85,25 s; danach Pipeline-Laden 10,33 s; drei Jobs im selben Prozess: 7,20 s, 6,63 s und 6,13 s (Custom-Avatar `nora`, ca. 152 ms/Chunk); GPU-Peak 5.765 MiB. **Custom-Avatar-Fallstrick:** AVTR-1s AvatarLoader resized jedes Bild direkt auf 1280×720; ein quadratisches 1024×1024-Bild wird deshalb verzerrt. `nora.png` muss vorab als 16:9-Bild (1280×720) mit proportional eingepasstem Porträt und weichem Hintergrundabschluss erzeugt werden. Mit dieser Vorverarbeitung rendert `nora` sauber. Das Hilfsskript liegt jetzt im Repo unter `tests\avtr1_make_portrait_1280x720.py`. Repo, Pixi-Umgebung und Caches liegen unter `D:\Apps\nora\server\avtr-1`.
7. **Lizenzen:** nichtkommerziell; für Noras vorgesehenen privaten Gebrauch prüfen und dokumentieren.
8. **WSL-Lebensdauer:** WSL kann die VM bei Prozessende herunterfahren; `prewarm: false` startet sie bei Bedarf neu. Portweiterleitung/Firewall muss für `127.0.0.1:8798` funktionieren.
9. **Aufwand:** realistisch 2–4 Arbeitstage inklusive Download/TRT-Build und Tests; kein „ein Abend“-Projekt.

---

## 7. Definition of Done

- [x] AVTR-1 läuft reproduzierbar unter WSL2/Ubuntu mit GPU und baut seine Engines lokal.
- [x] Nora hat ein Profil `avtr1`, das sich wie SadTalker/LatentSync in der bestehenden Engine-Auswahl verhält.
- [x] Ein AVTR-1-Job schreibt ein MP4 mit Noras Audio in `videos/` und liefert es über `/video/{name}` aus.
- [x] AVTR-1 verwendet das aktuelle `job["reference"]` (Canvas-Ausschnitt) für jeden Job und rendert mit dessen nativer `out_size`; 900×636 wurde ohne Zuschnitt/Verzerrung validiert. Der 1280×720-Contain/Crop-Fallback bleibt lediglich Reserve.
- [x] Fortschritt, Timeout, Abbruch, Fehlerfall und GPU-Freigabe sind getestet.
- [x] SadTalker und LatentSync laufen unverändert weiter; der Video-Button kann AVTR-1 wie SadTalker aktivieren. Solange der Video-Modus aktiv ist, bleibt Wav2Lip/HDTR ausgeschaltet; erst der zweite Klick auf den Video-Button schaltet den Video-Modus aus und aktiviert Wav2Lip/HDTR wieder.
- [x] Messwerte und Lizenz-/Installationshinweise sind im Repo dokumentiert.
- [x] Nora-README nennt **WSL2 mit Ubuntu 24.04.x LTS** (validiert 24.04.3 LTS) ausdrücklich als Voraussetzung; WSL-/Ubuntu-Installationsanleitungen selbst werden dort nicht dupliziert.


---

## 8. Aktueller Stand (Build 290)

- **WSL2-Profil `avtr1`:** implementiert, aktiv, lokal validiert; Bridge auf Port 8798, Browser-Referenz pro Job, native `out_size`, Bridge-/Pipeline-/Engine-Loading funktioniert. Die WSL-Engines werden nativ in `models\avtr-1` gebaut; alle sieben Engine-Dateien werden geprüft und die Pipeline geladen.
- **Installation:** `scripts\1st_install_all.cmd avtr1` (optional; `--help`/`-h`, `--dry-run`); vollständige Anleitung in [AVTR1_INSTALL.md](AVTR1_INSTALL.md). Der Installer importiert mit `HF_TOKEN` und bricht bei fehlenden/ungültigen Engines ab; der isolierte Mock-Test unter `nora-test` besteht.
- **Android-Echo-Schutz:** `ui.android_voice_interrupt: true` bleibt in Live aktiv; Video-Wiedergabe (`STATE.videoPlaying`) wird auf Android nicht als Nutzereingabe aufgenommen. Tippen auf das Mikrofon unterbricht und startet eine frische Aufnahme. Regressionstest: `tests\test_android_video_mode_echo_guard.py`.
- **Fortschritt:** `progress.video`/`progress.wad2lip` unterstützen `dots`, `percent`, `none`; lokale Konfiguration steht auf `none`/`none`. Tests: `tests\test_progress_modes.py`, `tests\test_progress_display_browser.py`.
- **Tests:** reproduzierbare, repo-relative Suite unter `tests\` (Unit, Browser, AVTR-1 WSL; keine absoluten Pfade). Siehe `tests\README.md`.
- **Windows-native Nachfolgeplanung:** eigener Plan [AVTR1_Windows-Nativ-Plan.md](AVTR1_Windows-Nativ-Plan.md). Öffentliches Vorbereitungs-Repo `rainman74/avtr-1-win` ist angelegt und mit `avtr-1-custom` (`main`, `eb1e5a8`) gespiegelt; Arbeitskopie `server\avtr-1-win`. Dortiges Ziel: eigenes Nora-Profil `avtr1-win` (Port 8799), bestehendes Profil `avtr1` unverändert, Windows-Plugin-DLL und Warp-TensorRT als Pflicht, primär gemeinsames Nora-venv, separates `venv-avtr1-win` nur als dokumentierter Fallback.
- **Noch offen:** vollständige P4-Messmatrix über PC-/Handy-Viewports; Windows-native Migration selbst (erst nach Plan-Freigabe/Abnahme).
