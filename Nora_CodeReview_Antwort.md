# Nora – Antwort auf das Code-Review und Bitte um finale Bewertung

**Stand:** Build 290, Build-Commit `fef9a85` (18.12.2026); Doku-/Plan-Commits danach.  
**Grundlage:** `Nora_Analyse_fuer_KI.md`; der Umsetzungsstatus wurde am aktuellen Build `fef9a85` geprüft und um den AVTR-1-Video-Renderer ergänzt.

---

## 1. Prämissen dieses Voice-Agenten

Nora ist **kein** Versuch, einen kommerziellen Cloud-Dienst oder ein Multi-User-SaaS nachzubauen. Die Idee und das Vorbild kommen von **Nora und Emma auf [Nuance Labs](https://app.nuancelabs.ai/)**. Nora ist eine eigenständige lokale Umsetzung dieser Idee – kein Koprodukt, kein Rebranding und keine Übernahme von deren Code oder Modellen.

Die entscheidenden Vorgaben waren von Anfang an:

- **Normale Hardware:** Nora muss auf einem gewöhnlichen Windows-PC mit **nur 10 GB VRAM** laufen.
- **Lokal First / Low VRAM First:** Sprachausgabe, Lippenanimation und Video laufen auf dem eigenen Rechner. Cloud ist nur dort vorhanden, wo sie für Qualität/Tempo sinnvoll ist (DeepSeek für das LLM, Groq für STT mit lokalem Whisper-Fallback).
- **So gut und so schnell wie möglich:** innerhalb dieser finanziellen und hardwaremäßigen Grenzen.
- **Ein persönlicher Assistent im LAN:** keine Öffentlichkeitsplattform, keine vielen gleichzeitigen Nutzer, kein 24/7-Betrieb mit Redundanz.
- **Abstriche ausdrücklich gewünscht:** Wo ein Cloud-Dienst schneller, natürlicher oder sicherer wäre, wurde bewusst eine lokale, sparsamere Lösung gewählt. Das sind keine unentdeckten Fehler, sondern bewusste Designentscheidungen.

Diese Prämissen sollen bei der Bewertung ausdrücklich zugrunde gelegt werden. Es wäre nicht fair, Nora an den Anforderungen eines öffentlichen SaaS oder eines unbegrenzten GPU-Budgets zu messen.

---

## 2. Sicherheits-Härtung: aktuell bewusst keine Priorität

**Die Härtung für einen öffentlichen oder feindlichen Netzwerkzugriff hat derzeit ausdrücklich keine Priorität.** Nora wird nur im LAN betrieben und ist dort für den Betreiber/internen Gebrauch bestimmt. Deshalb wurden S2–S14 aus dem Review **nicht** umgesetzt. Das ist eine bewusste Betreiberentscheidung und kein Versehen.

Trotzdem wurde **S1** behoben, weil die Pfad-Ausbruch-Lücke mit geringem Aufwand zu schließen war. Zusätzlich wurde bei F12 die Prozessbeendigung auf die eigene Nora-Installation begrenzt.

Wenn Nora jemals aus dem Internet oder aus nicht vertrauenswürdigen Netzen erreichbar sein soll, müssen S2–S14 vorher neu bewertet und umgesetzt werden. Für den aktuellen LAN-Betrieb gilt die Härtung ausdrücklich als nachrangig.

---

## 2.1 Installation: behoben und vollständig lokal nach Anleitung möglich

Der im Review beschriebene **Installationsfehler ist behoben**. Insbesondere F1 (fehlendes `logs`-Verzeichnis bei einem frischen Klon, wodurch der Start vor dem Logger scheiterte) ist in Build 264 korrigiert: Das Verzeichnis wird vor der ersten Logausgabe angelegt. Die übrigen Installer- und Einrichtungsfindings (u. a. F2, F9–F11, F14) wurden in Build 266 ebenfalls erledigt.

Damit lässt sich Nora nach der Anleitung auf einem frischen Rechner **vollständig lokal einrichten, bauen bzw. installieren**: Git LFS, `scripts\1st_install_all.cmd`, `install_env`, `install_models`, Zertifikats- und Firewall-Schritt. Die Modelle und Laufzeitumgebung liegen lokal unter `D:\Apps\nora`; es ist keine gehostete Nora-Installation nötig. Für die Cloud-Pfade (DeepSeek/Groq) sind lediglich die vorgesehenen API-Schlüssel zu hinterlegen; lokales Whisper bleibt als STT-Fallback verfügbar.


**Optionaler AVTR-1-Video-Renderer:** Seit Build 274/275 gibt es zusätzlich das Video-Profil `avtr1` mit eigenem AVTR-1-Renderer. Der optionale Installer `scripts\1st_install_all.cmd avtr1` (Build 285/286; `--help`/`-h`, `--dry-run`) richtet die WSL2-Pipeline samt Modellen und TensorRT-Engines ein und validiert sie. Die vollständige Anleitung steht in `AVTR1_INSTALL.md`. Das bestehende Verhalten von SadTalker/LatentSync und des Live-Wav2Lip-Pfads bleibt erhalten; in Nora ist aktuell `video.engine.profile: avtr1` gesetzt.

---

## 3. Was aus dem Code-Review umgesetzt wurde

### Fehler (F1–F22): vollständig umgesetzt – 22/22

| Build | Findings |
|---|---|
| **Build 264** | F1 – `logs`-Verzeichnis auf frischen Klons rechtzeitig anlegen |
| **Build 265 (QuickWins)** | F7, F9, F13, F16, F20, F21 |
| **Build 266 (Cluster 2)** | F2, F4, F8, F10, F11, F12, F14, F15 |
| **Build 269 (Cluster 3/4)** | F3, F5, F6, F17, F18, F19, F22 |

Damit sind alle 22 Fehler-Findings aus dem Review erledigt: Installerfehler, Konfigurationsverschlucken, Prozess-Pfadprüfung, Zertifikats-IP, Video-Aufräumen, Piper-Fehlerpfade, mehrzeilige WebSocket-Fehler, Sprecherkennung, VAD, Abbruch, Textnormalisierung und die übrigen Punkte.

### Tempo (T1–T18): 14 erledigt, 1 teilweise, 3 absichtlich offen

**Umgesetzt:**

- **Build 265:** T4 (`boxes.json` erhalten), T12 (Asset-Cache), T13 (Prompt-Zeitstempel ans Ende)
- **Build 269:** T1 (persistenter Piper-Worker), T2/T5 (Lippenbilder in 24er-Blöcken, erste Audio-/Bildblock-Streaming, `frames_more`), T3 (Video nur Text; `/api/chat` ohne Lippenbilder), T8 (Groq-Timeout 20 s und 5 Minuten lokaler Fallback), T10 (Vorberechnung von Originalbild, HF-Bild und Shift-Geometrie; HDTR-Masken später zusätzlich gecacht), T11 (binäre Lippenbildübertragung), T15 (erster Block sofort), T16 (300 ms nur am Anfang, danach ~50 ms), T17 (HTTP-Keepalive 600 s und Vorwärmen beim Sprechbeginn), T18 (Audio wird während des Sprechens laufend gesendet)
- **Build 270:** Wav2Lip-96 auf **Batch 24** umgestellt, neue TensorRT-Engine gebaut und mit LFS veröffentlicht; HDTR-Masken-/Feather-Cache und gecachte Shift-Geometrie

**Teilweise umgesetzt:**

- **T9:** Die kleineren 24er-Blöcke sind aktiv, die Wav2Lip-96-TensorRT-Engine wurde neu für Batch 24 gebaut. **Nicht umgesetzt bleibt das separate HDTR-Batching:** Das HDTR-ONNX ist mit festem Batch 1 exportiert und wird weiterhin pro Bild ausgeführt. Für den Rest wären eine dynamische Batch-Dimension im HDTR-ONNX, eine passende TensorRT-Engine und eine geblockte HDTR-Verarbeitung im Worker nötig. Das ist kein Masken-Caching-Problem mehr.

**Absichtlich nicht umgesetzt (zurückgestellt):**

- **T6:** GPU-Abbruch je Auftrag / nur ein Auftrag
- **T7:** SadTalker nur bei Bedarf laden und danach beenden
- **T14:** TensorRT-Caches für `sm86` verkleinern/außerhalb des Repos lagern

### Natürlichkeit & Gesprächsfluss (L1–L12): 8 umgesetzt, 4 zurückgestellt, 1 teilweise

**Umgesetzt:**

- **Build 265:** L3 – 30-ms-Ausblendung beim Unterbrechen, weicher Mundschluss
- **Build 267:** L2 (Mund-Crossfade/Halten), L4 (Zuhörhaltung nur bei Sprache), L5 (PC-Unterbrechung mit Sustain; in Build 270 für die neue AudioWorklet-Messung nachjustiert), L6 (Satzpausen), L8-Timing (asymmetrisches Blinzeln, Blinzeln beim Sprecherwechsel, seltener beim Zuhören), L11 (deutsche Textnormalisierung, Abkürzungen, Zahlen, Zeiten, Einheiten, Markdown/Emojis), L12 (Bild beim Sprechbeginn, Sichtbezug-Gating)
- **Build 271:** Unterbrochener Antworttext wird im Chatverlauf als `Nora (unterbrochen): …` angezeigt

**Teilweise:**

- **L8-Blickbewegung:** nicht umgesetzt. Ein synthetischer Blickwechsel durch Verschieben der Augenregion wurde in Build 268 wieder entfernt, weil er als sichtbarer Sprung wahrgenommen wurde. Für echte Blickbewegungen wären neue Augenbilder/Assets nötig; das Blinzel-Timing bleibt umgesetzt.

**Ausdrücklich zurückgestellt:**

- **L1:** Denkhaltung mit Blick/Neigung + „Hm“
- **L7:** Kopfbewegung passend zur Betonung
- **L9:** persistentes Gedächtnis / Zusammenfassung je Nutzer
- **L10:** LLM-gesteuerte Stimmung/Tempo/Variation

### Sicherheit (S1–S14)

- **S1 erledigt** (Build 265): `/video/{name}` nur noch einfache `.mp4`-Dateinamen; Traversal-/Laufwerks-/UNC-Pfade liefern 404.
- **S2–S14 nicht umgesetzt** – wegen der ausdrücklichen LAN-only-Entscheidung hat Härtung derzeit keine Priorität. Dazu zählen Bindung/Login/Firewall, Origin-Prüfung, CA-Schlüssel, Worker-Absicherung, Standarddomain, Upload-/Job-Grenzen, Download-Prüfsummen, PyTorch-CVE, gemeinsamer Verlauf, Status-Pfadleck, FFmpeg-Protokolle, CA-Fingerprint und separate API-Key-.env.

### Zusatz aus dem Review

- **§5 Zusatz umgesetzt** (Build 269): 16-kHz-Resampling nutzt `soxr`; ein 9,5-kHz-Testton wird sauber gefiltert (Alias-RMS ca. 0,0014).

### Weitere Punkte aus dem Review (nicht als F/T/L nummeriert)

- **Automatisierte Tests:** seit Build 290 gibt es eine feste, repo-relative Testsuite unter `tests\` (Unit-, Browser- und AVTR-1-WSL-Tests; siehe `tests\README.md`). Keine absoluten Maschinenpfade; die Testskripte sind nach ihrer Aufgabe benannt.
- **Struktur:** `server/app.py` und `lipsync_worker.py` wurden nicht in Module aufgeteilt; die großen Dateien bleiben technische Schuld.
- **Breite `except`-Blöcke:** einzelne stille Fehler wurden sichtbar gemacht (u. a. F8, F15, Piper, STT); keine systematische Bereinigung aller Blöcke.
- **Toter Code:** nicht vollständig bereinigt.
- **Vollständig lokales Profil:** nicht eingeführt; DeepSeek und Groq bleiben die Standardpfade, lokale Whisper ist Fallback. Das entspricht der bisherigen Konfiguration und ist ein bewusster Kompromiss.
- **M1/M3 (Modellwechsel):** nicht umgesetzt; bleiben Zukunftsideen. **M2 (AVTR-1 als Video-Renderer)** ist dagegen seit Build 274/275 umgesetzt (WSL2-Profil `avtr1`, Port 8798); die Windows-native Variante `avtr1-win` ist geplant und hat ein eigenes öffentliches Vorbereitungs-Repo (siehe unten).

### AVTR-1-Video-Renderer (seit Build 274/275; nicht Teil des ursprünglichen Review-Fragenkatalogs)

- **Profil und Renderpfad:** `video.engine.profile: avtr1`, Bridge `http://127.0.0.1:8798`; `render_avtr1()` in `server\app.py`, Bridge `server\avtr1_bridge\server.py`. AVTR-1 nutzt pro Job das aktuelle Browser-Referenzbild (`job["reference"]`) und rendert mit dessen nativer `out_size` (900×636 validiert); es gibt keinen festen Avatar und keinen unnötigen 1280×720-Zuschnitt.
- **Video-Modus:** AVTR-1 ist das aktive Video-Profil. Solange der Video-Modus aktiv ist, werden weder Wav2Lip noch HDTR aufgerufen; der zweite Klick auf den Video-Button beendet den Video-Modus wie bisher. SadTalker und LatentSync bleiben als Profile erhalten.
- **AVTR-1-Renderer:** WSL2/Ubuntu, Python/Pixi-Umgebung, TensorRT 10.11/CUDA 12; sieben Engine-Dateien (AVTR1 Encode/Decode, HuBERT, Decoder, ModNet, Stitch, Warp mit `libgrid_sample_3d_plugin.so`). Die Bridge hält die Pipeline im Prozess, cacht Avatare/Größe und rendert ein MP4 mit Noras Audio; Fortschritt 0–100 % wird auf Noras Video-Status 20–80 % abgebildet.
- **Validierung:** API-Job 900×636 warm ca. 11,6 s, kalt ca. 19,2 s inkl. Pipeline-Laden; Offline 7,70 s Audio → 195 Frames / 7,8 s, direkte 900×636-Referenz 7,06 s Render, GPU-Peak ca. 5,4–5,8 GB auf RTX 3080 10 GB. Der Installer prüft seit Build 286 alle sieben Engine-Dateien und lädt die echte Pipeline als Smoke-Test; ein Mock-Test deckt die Installerlogik isoliert ab.
- **Android-Rückmeldung (Build 287–289):** Die automatische Android-Sprachunterbrechung bleibt im Live-Modus aktiv, wird aber im Video-Modus während der Wiedergabe des Video-Elements ausgesetzt (`STATE.videoPlaying`); sonst würde Nora ihr eigenes Video-Audio als „Du“-Eingabe erkennen und sich in einer Endlosschleife selbst antworten. Tippen auf das Mikrofon unterbricht und startet eine frische Aufnahme. Regressionstest im Repo.
- **Fortschritt (Build 290):** `progress.video`/`progress.wad2lip` unterstützen `dots`, `percent` und `none`; die lokale Konfiguration steht auf `none`/`none`.
- **Windows-native Nachfolgeplanung:** Der WSL2-Pfad bleibt vollständig funktionsfähig; das öffentliche Repo <https://github.com/rainman74/avtr-1-win> ist angelegt und mit `rainman74/avtr-1-custom` (`main`, `eb1e5a8`) gespiegelt. Der Plan [AVTR1_Windows-Nativ-Plan.md](AVTR1_Windows-Nativ-Plan.md) sieht ein eigenes Nora-Profil `avtr1-win` (Port 8799, ohne Einfluss auf `avtr1`), eine eigenständige Windows-Anleitung im öffentlichen Repo, Plugin-DLL + Warp-TRT als Pflicht sowie primär das gemeinsame Nora-venv vor; ein separates `venv-avtr1-win` ist nur dokumentierter Fallback. Die Migration ist noch nicht umgesetzt.

---

## 4. Zusätzliche Korrekturen nach dem Review

- **Build 268:** Whisper liefert jetzt `verbose_json`; Segmente mit hohem `no_speech_prob`/sehr schlechtem `avg_logprob` werden verworfen. Dadurch löst Lachen/Husten nicht mehr so leicht ein halluziniertes „Vielen Dank.“ aus. Außerdem wurde der synthetische Blick-Sprung entfernt.
- **Build 268:** Health-Status wird bei „offline“ automatisch alle 4 s aktualisiert, statt nach einem Neustart dauerhaft falsch stehen zu bleiben.
- **Build 269/270:** AudioWorklet statt `requestAnimationFrame` für die Mikrofonerkennung, PCM-Streaming mit Vorlauf und abbrechbares STT; Desktop-Unterbrechungsschwelle an die neue RMS-Messung angepasst (0,04 RMS, 120 ms Sustain).
- **Build 272:** SadTalker blieb bei 80 % hängen, weil `stop_lipsync_worker()` auf Windows `conn.lport` verwendete, psutil dort aber `conn.laddr.port` liefert. Dadurch blieb der Wav2Lip-Worker auf der GPU und SadTalker renderte extrem langsam (bis ~37 s/Bild). Die Portabfrage ist korrigiert; live getestet: `_stop_nora_listener(8790)` beendet den Worker und Port 8790 ist frei. Bei einem erneuten Videoauftrag sollte der Render nun normal durchlaufen.

- **Build 273:** SadTalker-Video-Fortschritt wird aus den echten tqdm-Prozenten im Worker-Log gelesen statt minutenlang bei 80 % zu stehen.
- **Build 274/275:** AVTR-1 als zusätzliches Video-Profil per WSL2-Bridge; dynamische Browser-Referenz, native Ausgabegröße, `start_wsl.cmd`/`stop_wsl.cmd`; `start_all.cmd`/`stop_all.ps1` beziehen die AVTR-1-Bridge ein.
- **Build 276–284:** UI-Statusmeldungen und zustandsabhängige Tooltips vereinheitlicht/vereinfacht, Audio-/Vision-Statuslogs, Avatar-Blur reduziert, Engine-Info auf der Setup-Seite, Audio-Statistiken im Hauptheader, Crossfade 500 ms, normalisierte WebSocket-Statusmeldungen.
- **Build 285/286:** AVTR-1-Installerpfad `scripts\1st_install_all.cmd avtr1` mit `--help`/`-h`/`--dry-run` vervollständigt; Engine-Existenz-/Größenprüfung und Pipeline-Lade-Smoke-Test im Installer.
- **Build 287–289:** Android-Echo-Schutz (automatische Unterbrechung im Video-Modus ausgesetzt; Wiedergabe des Video-Elements wird nicht als Nutzereingabe erkannt).
- **Build 290:** Fortschritt `none` für Video und Live-Wav2Lip ergänzt/dokumentiert und lokal auf `none`/`none` gestellt.

---

## 5. Verifikation am aktuellen Build 290

- Dienste laufen auf **Build 290**, `/api/health`: `stt_ready=True`, `lipsync=wav2lip`, `enhancer=hdtr-rt`, `video_engine=avtr1`, `progress={"video":"none","wad2lip":"none"}`, `android_voice_interrupt=True`.
- **AVTR-1:** Bridge auf 8798 bereit; Profil `avtr1` aktiv; Installer-/Engine-Smoke-Test und isolierter Mock-Installertest bestanden. API-Job 900×636: warm ca. 11,6 s, kalt ca. 19,2 s; Offline-Referenztest 195 Frames / 7,06 s Render; GPU-Peak ca. 5,4–5,8 GB; Hintergrund bleibt nach RGBA→RGB-Konvertierung erhalten.
- **Testsuite:** Unit-Tests (`test_server_runtime_helpers.py`, `test_video_and_history_helpers.py`, `test_speech_text_and_vision_helpers.py`, `test_process_path_guard.py`, `test_progress_modes.py`) und Browser-Tests (`test_voice_barge_in_browser.py`, `test_interrupted_answer_browser.py`, `test_audio_fade_browser.py`, `test_android_video_mode_echo_guard.py`, `test_progress_display_browser.py`) erfolgreich ausgeführt; alle Skripte ohne absolute Maschinenpfade.
- **Fortschritt:** Browser-Test bestätigt `none` → `display:none`, `dots` → Flex-Punkte, `percent` → sichtbarer Prozentwert; `/api/health` liefert beide Werte als `none`.
- **Android:** Simulation mit Android-User-Agent: während Video-Wiedergabe kein `interrupt`, keine `audio_chunk`-Sendung und kein Recorder; Live-Modus bleibt für Barge-in armiert; keine Browserfehler.
- **Live:** unveränderte Live-Kette (AudioWorklet/PCM, Piper, Wav2Lip, soxr, Abbruchtext) durch die vorhandene Testsuite abgedeckt; der persistente Piper-Worker und die 24er-Wav2Lip-Blöcke bleiben aktiv. HDTR-Batching bleibt offen (siehe T9).
- **Greenfield-Installation:** `1st_install_all.cmd avtr1` und der übrige Nora-Installer wurden mit Fakes/Stubs isoliert geprüft; der reale AVTR-1-Engine-Build wurde lokal auf RTX 3080 10 GB validiert.
- **Windows-native:** Repo `rainman74/avtr-1-win` öffentlich angelegt, mit `rainman74/avtr-1-custom` (`main`, `eb1e5a8`) gespiegelt; Arbeitskopie `server\avtr-1-win`; Plan noch nicht umgesetzt.

## 6. Bitte um finale Bewertung

**An den Reviewer:** Bitte gib auf Basis des aktuellen Builds 290 (`fef9a85`) eine **finale Bewertung** ab.

Bitte bewerte ausdrücklich **nicht** gegen die Anforderungen eines öffentlichen SaaS, sondern unter den oben genannten Prämissen:

1. **Agent und Funktionen:** Wie gut erfüllt Nora ihre Aufgabe als persönlicher lokaler Voice-Avatar auf einem normalen PC mit 10 GB VRAM?
2. **Natürlichkeit und Bedienung:** Wie stimmig sind Sprache, Lippenbilder, Blinzeln, Pausen, Unterbrechung und Verlauf?
3. **Tempo und Stabilität:** Wie gut ist die Latenz vom Sprechende bis zum ersten Ton/Bild? Wo bleiben die größten Engpässe?
4. **Codequalität:** Wie wartbar, nachvollziehbar und robust ist der Code? Wo ist technische Schuld akzeptabel, wo nicht mehr?
5. **Bewusste Abstriche:** Welche Kompromisse (LAN-only, kein Multi-User, Cloud-STT/LLM, HDTR pro Bild, TTS-Qualität, ausstehende Härtung) sind unter den Prämissen vertretbar – und welche würden bei einer Erweiterung zuerst wehtun?
6. **AVTR-1-Video-Renderer:** Bewerte Qualität, Latenz, Speicherbedarf und Bedienung des neuen AVTR-1-Video-Renderers (WSL2, nativer Viewport, optionaler Installer) im Vergleich zu SadTalker/LatentSync und im Verhältnis zur geplanten Windows-nativen `avtr1-win`-Variante.
7. **Gesamturteil:** Eine klare Einschätzung mit Stärken, verbleibenden Risiken und einer Empfehlung, ob Nora für den vorgesehenen privaten LAN-Betrieb „gut genug“ ist – und was für eine nächste Version Priorität hätte.

Die Bewertung soll auch klar benennen, welche Findings bewusst nicht umgesetzt wurden und ob diese Entscheidungen unter den genannten Prämissen tragfähig sind.
